from dataclasses import dataclass
import uuid
from sqlalchemy import select
from .. import config, voice
from ..models import Message
from .models import AudioSentence, HeardPosition


@dataclass(frozen=True)
class AudioTargetRef:
    message_id: int | None = None
    sentence_id: str | None = None
    relation: str = 'last_heard'
    quote: str | None = None


@dataclass(frozen=True)
class PlaybackCursor:
    device_id: str
    call_id: str
    sentence_id: str
    offset_ms: int
    sequence: int
    ended: bool


@dataclass(frozen=True)
class ResolvedAudio:
    sentence_ids: list[str]
    text: str
    resolution: str = 'exact'
    spans: dict | None = None


def checked_sentence(db, sentence_id, conversation_id=None):
    row = db.get(AudioSentence, sentence_id)
    if row is None or (conversation_id is not None and row.conversation_id != conversation_id):
        raise ValueError('Audio unavailable')
    for mid in (row.source_message_id, row.message_id):
        if mid is not None:
            msg = db.get(Message, mid)
            if msg is None or msg.deleted_at is not None or msg.conversation_id != row.conversation_id:
                raise ValueError('Audio source unavailable')
    if not row.complete or not (config.UPLOAD_DIR / row.file_path).is_file():
        raise ValueError('No complete recording for this sentence')
    return row


def save_sentence(db, reply_id, ordinal, text, pcm: bytes, rate: int,
                  conversation_id: int, source_message_id: int, complete=True):
    from .audio_analysis import lock_source
    lock_source(db,source_message_id,conversation_id)
    msg = db.get(Message, source_message_id)
    if not msg or msg.deleted_at is not None or msg.conversation_id != conversation_id:
        raise ValueError('Invalid audio source')
    if not pcm or len(pcm) % 2 or rate not in (16000, 24000, 48000) or ordinal < 0:
        raise ValueError('Invalid sentence audio')
    old = db.scalar(select(AudioSentence).where(AudioSentence.reply_id == reply_id, AudioSentence.ordinal == ordinal))
    if old:
        if old.source_message_id != source_message_id or old.text != text:
            raise ValueError('Conflicting audio retry')
        return old
    row = AudioSentence(id=uuid.uuid4().hex, reply_id=reply_id, ordinal=ordinal, text=text,
                        conversation_id=conversation_id, source_message_id=source_message_id,
                        duration_ms=round(len(pcm)*500/rate), complete=complete,
                        file_path=voice.write_wav(pcm,rate))
    db.add(row); db.flush()
    return row


def bind_reply(db, reply_id, message_id):
    msg = db.get(Message, message_id)
    for row in db.scalars(select(AudioSentence).where(AudioSentence.reply_id == reply_id)):
        if msg is None or msg.role != 'assistant' or msg.conversation_id != row.conversation_id:
            raise ValueError('Invalid reply binding')
        row.message_id = message_id


def purge_message_audio(db,message_ids, *, preserve_gap_evidence=False):
    """Purge derived evidence with its source when trash retention expires, or a conversation is removed."""
    from .models import AudioAnalysis,WordAlignment,TranscriptConfirmation,LearningEvidence,TutorPlanRecord
    ids=set(message_ids);paths=set()
    from ..gap_learning.evidence import purge_sources
    if not preserve_gap_evidence:
        purge_sources(db,ids)
    from . import coaching
    if coaching.enabled():
        from .coaching_models import CoachingObservation
        for observation in db.scalars(select(CoachingObservation)):
            if ids.intersection(int(mid) for mid in observation.sources):
                db.delete(observation)
    rows=list(db.scalars(select(AudioSentence).where(
            AudioSentence.source_message_id.in_(ids)|AudioSentence.message_id.in_(ids))))
    sentence_ids={row.id for row in rows}
    targets={f'user:{mid}' for mid in ids}|sentence_ids
    analyses=list(db.scalars(select(AudioAnalysis).where(
            AudioAnalysis.target_audio_id.in_(targets)|AudioAnalysis.consent_source_message_id.in_(ids))))
    analysis_ids={row.id for row in analyses}
    for cls,condition in [
        (HeardPosition,HeardPosition.sentence_id.in_(sentence_ids)),
        (WordAlignment,WordAlignment.sentence_id.in_(sentence_ids)),
        (TutorPlanRecord,TutorPlanRecord.source_message_id.in_(ids)),
        (TranscriptConfirmation,TranscriptConfirmation.analysis_id.in_(analysis_ids)|TranscriptConfirmation.source_message_id.in_(ids)|TranscriptConfirmation.confirmation_message_id.in_(ids)),
        (LearningEvidence,LearningEvidence.source_message_id.in_(ids)|LearningEvidence.event_id.in_(analysis_ids))]:
        db.query(cls).filter(condition).delete(synchronize_session='fetch')
    for row in analyses:db.delete(row)
    for plan in db.scalars(select(TutorPlanRecord)):
        if plan.topic.get('message_id') in ids:plan.topic={}
    for row in rows:
        paths.add(row.file_path);db.delete(row)
    return paths


def update_playback(db, conversation_id, cursor: PlaybackCursor):
    row = checked_sentence(db, cursor.sentence_id, conversation_id)
    if (type(cursor.sequence) is not int or cursor.sequence < 0 or type(cursor.offset_ms) is not int
            or not 0 <= cursor.offset_ms <= row.duration_ms + 200 or type(cursor.ended) is not bool):
        raise ValueError('Invalid playback position')
    old = db.get(HeardPosition, (cursor.device_id, cursor.call_id))
    if old and cursor.sequence <= old.sequence:
        return
    if old is None:
        old = HeardPosition(device_id=cursor.device_id, call_id=cursor.call_id)
        db.add(old)
    old.conversation_id, old.sentence_id = conversation_id, row.id
    old.offset_ms, old.sequence, old.ended = min(cursor.offset_ms,row.duration_ms), cursor.sequence, cursor.ended
    db.flush()


def resolve_audio_target(db, ref: AudioTargetRef, device_id, call_id, conversation_id) -> ResolvedAudio:
    if ref.sentence_id:
        rows = [checked_sentence(db, ref.sentence_id, conversation_id)]
    elif ref.message_id:
        rows = list(db.scalars(select(AudioSentence).where(AudioSentence.message_id == ref.message_id).order_by(AudioSentence.ordinal)))
        rows = [checked_sentence(db, row.id, conversation_id) for row in rows]
    elif ref.relation == 'last_heard':
        cursor = db.get(HeardPosition, (device_id, call_id))
        rows = [checked_sentence(db, cursor.sentence_id, conversation_id)] if cursor else []
    else:
        rows = []
    if not rows:
        raise ValueError('请指定要研究的消息；没有可靠的刚才播放位置')
    if ref.quote:
        matches = [row for row in rows if ref.quote.casefold() in row.text.casefold()]
        if len(matches) != 1 or matches[0].text.casefold().count(ref.quote.casefold()) != 1:
            raise ValueError('这段文字对应不止一处，请指定句子')
        if ref.quote.strip().casefold()==matches[0].text.strip().casefold():
            return ResolvedAudio([matches[0].id], matches[0].text)
        from .audio_analysis import align_words,quote_span
        try:
            row=matches[0];a,b=quote_span(align_words(db,row.id),ref.quote)
            return ResolvedAudio([row.id],ref.quote,'exact',{row.id:(a,min(b,row.duration_ms))})
        except Exception:
            return ResolvedAudio([matches[0].id], matches[0].text, 'whole_sentence')
    return ResolvedAudio([row.id for row in rows], ' '.join(row.text for row in rows))
