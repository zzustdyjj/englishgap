from dataclasses import asdict, dataclass
from sqlalchemy import select
from .. import config
from ..models import Message, Gap
from .models import LearningEvidence


@dataclass(frozen=True)
class LearningEvent:
    event_id: str
    kind: str
    source_message_id: int
    gap_id: int | None = None
    audio_ref: int | None = None
    consent_scope: str | None = None
    origin: str = 'conversation'


def record_learning_event(db, event: LearningEvent) -> str:
    """Record evidence only. Existing review transactions remain sole schedule writers."""
    if not event.event_id or event.kind not in {'explained', 'shadowed', 'hinted', 'independent_pass', 'spontaneous', 'fail'}:
        raise ValueError('Invalid learning event')
    msg = db.get(Message, event.source_message_id)
    from ..voice_intent_rollout import learning_allowed
    if msg is None or msg.deleted_at is not None or not learning_allowed(msg):
        raise ValueError('Source message unavailable')
    if event.gap_id is not None and db.get(Gap, event.gap_id) is None:
        raise ValueError('GAP unavailable')
    if event.origin == 'pronunciation':
        audio = db.get(Message, event.audio_ref) if event.audio_ref else None
        if (event.consent_scope != 'explicit' or audio is None or audio.deleted_at is not None
                or audio.role != 'user' or audio.conversation_id != msg.conversation_id
                or not audio.audio_path or not (config.UPLOAD_DIR / audio.audio_path).is_file()):
            raise ValueError('Pronunciation needs an explicitly selected recording')
    data = asdict(event)
    previous = db.get(LearningEvidence, event.event_id)
    if previous:
        if previous.payload != data:
            raise ValueError('Event ID was reused with different evidence')
        return previous.event_id
    db.add(LearningEvidence(event_id=event.event_id, source_message_id=msg.id, kind=event.kind, payload=data))
    db.flush()
    return event.event_id


def is_shadowed(db, message_id: int) -> bool:
    return db.scalar(select(LearningEvidence.event_id).where(
        LearningEvidence.source_message_id == message_id, LearningEvidence.kind == 'shadowed').limit(1)) is not None


def allow_extracted_item(db, conv, item: dict, audio_map=None) -> bool:
    if (item.get('evidence') or {}).get('kind') in {'playback_control', 'shadowing', 'hesitation'}:
        return False
    if item.get('category') != '发音' and (item.get('unit') or {}).get('type') != 'pronunciation':
        return True
    # A model-generated assertion of consent is insufficient; require recorded audio guidance.
    ids = [m.id for m in conv.messages if m.deleted_at is None]
    for row in db.scalars(select(LearningEvidence).where(LearningEvidence.source_message_id.in_(ids))):
        data = row.payload
        if data.get('origin') == 'pronunciation' and data.get('consent_scope') == 'explicit':
            audio = db.get(Message, data.get('audio_ref'))
            ref=(item.get('encounter') or {}).get('audio_ref')
            if (audio and audio.deleted_at is None and audio.audio_path
                    and (audio_map or {}).get(ref)==audio.audio_path):
                return True
    return False
