"""Atomic, tenant-local replacement of a completed pair; never appends a turn."""
import copy
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import select, JSON
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import Conversation, Message, Encounter, Gap, RecordBatch, ReviewAttempt
from . import maintenance_rollout, llm, correct
from .message_lock import editing


class MessageRewrite(Base):
    __tablename__ = 'message_rewrites'
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(index=True)
    conversation_id: Mapped[int] = mapped_column(index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


def snapshot(row):
    return {c.name: (v.isoformat() if isinstance(v, datetime) else copy.deepcopy(v))
            for c in row.__table__.columns if (v := getattr(row, c.name)) is not None}


def pair(db, message_id, expected_text, revision):
    msg = db.get(Message, message_id)
    if msg is None or msg.deleted_at:
        raise HTTPException(404, '原消息不存在或已移入垃圾箱')
    if msg.role != 'user' or msg.kind == 'incomplete':
        raise HTTPException(409, '只能重写已完成的问题')
    if msg.text != expected_text or msg.revision != revision:
        raise HTTPException(409, '这条消息已更新，请刷新后再修改')
    conv = db.get(Conversation, msg.conversation_id)
    if conv.organize_status == 'running':
        raise HTTPException(409, '正在整理这段对话，请稍后再修改')
    following = list(db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.id > msg.id).order_by(Message.id)))
    replies = []
    for m in following:
        if m.role != 'assistant': break
        replies.append(m)
    if len(replies) != 1 or replies[0].deleted_at:
        raise HTTPException(409, '这条问题还没有完整回答，或无法确认对应回答，请稍后重试')
    return conv, msg, replies[0]


def learning_plan(db, conv, sources):
    """Resolve provenance before paying for generation; ambiguity must never delete data."""
    from .gap_learning.models import GapEvidence
    ids={m.id for m in sources}
    rows=list(db.scalars(select(GapEvidence)))
    affected=[r for r in rows if ids.intersection(map(int,r.source_hashes)) and r.invalid_reason!='rewritten']
    by_gap={}
    for r in affected: by_gap.setdefault(r.gap_id,set()).add(r.source_id)
    batches={m.record_batch_id for m in sources if m.record_batch_id is not None}
    def uncertain():
        raise HTTPException(409,'这轮关联了无法精确拆分的早期合并学习记录，暂不能安全重写；原对话和学习数据已保留')
    changes=[]
    for enc in db.scalars(select(Encounter).where(Encounter.conversation_id==conv.id)):
        remove=ids|by_gap.get(enc.gap_id,set())
        records=copy.deepcopy(enc.source_records or {})
        if records:
            # A legacy fragment has no trustworthy message identity. Only allow removing
            # newer, identified contributions when the target is not in that fragment.
            if 'legacy' in records and (enc.record_batch_id in batches or
                    any(m.text and m.text in str(records['legacy']) for m in sources)):
                uncertain()
            keys={str(mid) for mid in remove}&records.keys()
            if keys: changes.append((enc,{k:v for k,v in records.items() if k not in keys}))
        elif enc.gap_id in by_gap or enc.record_batch_id in batches:
            # No guessed substring mapping for legacy merged encounters.
            uncertain()
    attempts=[]
    for attempt in db.scalars(select(ReviewAttempt).where(ReviewAttempt.conversation_id==conv.id,
                                                         ReviewAttempt.mode=='chat')):
        remove=ids|by_gap.get(attempt.gap_id,set())
        if attempt.source_message_id is not None:
            if attempt.source_message_id in remove: attempts.append(attempt)
            continue
        candidates={r.source_id for r in rows if r.gap_id==attempt.gap_id and r.batch_id==attempt.record_batch_id
                    and r.payload.get('evidence',{}).get('quote')==attempt.answer_text}
        if candidates & remove:
            if len(candidates)>1: uncertain()
            attempts.append(attempt)
        elif not candidates and attempt.record_batch_id in batches:
            uncertain()
    return affected,changes,attempts


def invalidate_learning(db, conv, sources, audit):
    from .gap_learning.models import GapEvidence, ReviewOpportunity
    from .gap_learning.evidence import valid_row
    from .gap_learning.scheduling import rebuild
    from . import manage,extract
    affected,changes,attempts=learning_plan(db,conv,sources)
    ids={m.id for m in sources}
    gaps={r.gap_id for r in affected}|{e.gap_id for e,_ in changes}|{r.gap_id for r in attempts}
    audit['evidence']=[snapshot(r) for r in affected]
    audit['encounters']=[snapshot(e) for e,_ in changes]
    audit['reviews']=[snapshot(r) for r in attempts]
    for r in affected:
        r.invalid_reason='rewritten'
        source=db.get(Message,r.source_id)
        if source and not source.deleted_at: source.record_batch_id=None
    for enc,remaining in changes:
        if not remaining:
            db.delete(enc);continue
        # Rebuild the display from lossless contributions, using the original merge rules.
        parts=list(remaining.values());first=parts[0]
        for key in extract._MERGE_FIELDS: setattr(enc,key,copy.deepcopy(first.get(key)))
        for part in parts[1:]:
            if part.get('strength')=='strong' and enc.strength!='strong':
                enc.strength='strong';enc.evidence_kind=part.get('evidence_kind') or enc.evidence_kind
            seen={a['text'] for a in enc.attempts or []}
            enc.attempts=(enc.attempts or [])+[copy.deepcopy(a) for a in part.get('attempts') or [] if a['text'] not in seen]
            for key in ('clarified','level'):
                if part.get(key):setattr(enc,key,part[key])
            for key in ('scene','source_text','question','image_path','audio_path'):
                if not getattr(enc,key) and part.get(key):setattr(enc,key,part[key])
        enc.source_records=remaining
        # A clip may have been derived from the superseded fragment.
        enc.clip_path=None
    for attempt in attempts:db.delete(attempt)
    db.flush()
    for gid in gaps:
        gap=db.get(Gap,gid)
        if gap is None:continue
        audit.setdefault('gaps',[]).append(snapshot(gap))
        db.expire(gap,['encounters','reviews'])
        valid=any(valid_row(db,r) for r in db.scalars(select(GapEvidence).where(GapEvidence.gap_id==gid)))
        if not gap.encounters and not gap.reviews and not valid:manage.delete_gap(db,gap)
        else:rebuild(db,gid)
    for opp in db.scalars(select(ReviewOpportunity).where(
            ReviewOpportunity.source_id.in_(ids)|ReviewOpportunity.output_id.in_(ids))):db.delete(opp)
    # Old undo snapshots must not resurrect invalid evidence/merged content.
    for batch in db.scalars(select(RecordBatch).where(RecordBatch.conversation_id==conv.id)):
        batch.results=[r for r in batch.results or [] if r.get('gap_id') not in gaps]
        stale_keys={str(g) for g in gaps}|{f'enc:{e.id}' for e,_ in changes}
        batch.before={k:v for k,v in (batch.before or {}).items() if k not in stale_keys}
    from .tutor.models import PreferenceOperation
    for pref in db.scalars(select(PreferenceOperation).where(PreferenceOperation.source_message_id.in_(ids))):
        audit.setdefault('preferences',[]).append(snapshot(pref));db.delete(pref)
    from .tutor.audio import purge_message_audio
    purge_message_audio(db,ids,preserve_gap_evidence=True)


def rewrite(db, message_id, text, expected_text, revision=0):
    if not maintenance_rollout.enabled():
        raise HTTPException(404, 'Not Found')
    text = text.strip()
    if not text or len(text)>20000:
        raise HTTPException(400, '请输入修改后的问题（最多 20000 字）')
    initial = db.get(Message, message_id)
    if initial is None: raise HTTPException(404, '原消息不存在')
    with editing(initial.conversation_id):
        db.expire_all()
        conv, user, answer = pair(db, message_id, expected_text, revision)
        answer_version = (answer.text, answer.revision, answer.deleted_at)
        learning_plan(db, conv, [user, answer])
        # Detached history avoids today's summary/profile/material summaries containing
        # later turns. Keep original images; edited text supersedes original microphone audio.
        prefix = Conversation(id=conv.id, summary=None, summary_upto=None)
        from sqlalchemy.orm.attributes import set_committed_value
        before = list(db.scalars(select(Message).where(Message.conversation_id == conv.id,
            Message.id < user.id, Message.deleted_at.is_(None)).order_by(Message.id)))
        draft = Message(id=user.id, role='user', text=text, image_path=user.image_path,
                        more_images=user.more_images, created_at=user.created_at)
        set_committed_value(prefix, 'messages', before + [draft])
        from .main import _chat_history, _pool, _correction_of
        history = _chat_history(prefix)
        context = next((m.text for m in reversed(before) if m.role=='assistant'), None)
        correction = _pool.submit(correct.check, text, context)
        from . import omni_output
        native_path = None
        try:
            if omni_output.enabled(): reply,native_path = omni_output.collect(history)
            else: reply = llm.complete(history).strip()
            if not reply: raise llm.LLMError('回答为空，请重试')
        except (llm.LLMError,omni_output.OutputError) as e:
            raise HTTPException(502, str(e)) from e
        fix = _correction_of(correction)
        db.expire_all()
        conv, user, answer = pair(db, message_id, expected_text, revision)
        if (answer.text, answer.revision, answer.deleted_at) != answer_version:
            raise HTTPException(409, '原回答已变化，请刷新后再修改')
        audit = {'user':snapshot(user), 'assistant':snapshot(answer)}
        invalidate_learning(db, conv, [user, answer], audit)
        for m in (user, answer):
            m.revision += 1
            m.correction = None; m.audio_path = None; m.record_batch_id = None; m.misheard = False
        user.text, user.correction = text, fix
        answer.text = reply
        answer.audio_path = native_path
        conv.summary = None; conv.summary_upto = None
        db.add(MessageRewrite(message_id=user.id, conversation_id=conv.id, snapshot=audit))
        db.commit()
        from .tutor.coaching_observer import schedule
        schedule(user.id, answer.id)
        from .serializers import message_out
        return {'user':message_out(user), 'assistant':message_out(answer), 'conversation_id':conv.id}
