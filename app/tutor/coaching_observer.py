"""Bounded asynchronous observation, off the response critical path."""
from datetime import datetime, timezone
import json
import logging
import threading
from sqlalchemy import select
from .. import config, llm, tenant
from ..db import SessionLocal
from ..models import Message
from . import coaching
from .coaching_models import CoachingObservation
from .coaching_prompts import OBSERVATION_RULES

log = logging.getLogger(__name__)
_pool = tenant.ThreadPoolExecutor(max_workers=2, thread_name_prefix='teaching-observer')
_slots = threading.BoundedSemaphore(8)
_lock = threading.Lock()
_pending = set()


def analyze(messages):
    import litellm
    kwargs = llm._kwargs(config.LLM_MODEL, messages)
    kwargs.update(timeout=20, num_retries=0, max_tokens=1400)
    response = litellm.completion(**kwargs)
    return llm.parse_json(response.choices[0].message.content or '{}')


def observe(user_id, reply_id, ctx=None, heard=None, control=False):
    if not coaching.enabled():
        return
    with SessionLocal() as db:
        user, reply = db.get(Message, user_id), db.get(Message, reply_id)
        if (not user or not reply or user.deleted_at or reply.deleted_at or user.kind=='incomplete'
                or not coaching.observable(user.text) or db.get(CoachingObservation, user_id)):
            return
        ctx = ctx or coaching.request_context(user)
        if ctx.user_text != user.text:
            return
        previous = list(db.scalars(select(Message).where(Message.conversation_id == user.conversation_id,
            Message.id < user_id, Message.deleted_at.is_(None), Message.kind.is_(None), Message.role.in_(['user', 'assistant']))
            .order_by(Message.id.desc()).limit(6)))
        from .evidence import is_shadowed
        payload = {'history': [{'role': m.role, 'text': m.text[:2000]} for m in reversed(previous)],
                   'user': user.text[:4000], 'reply': reply.text[:2000], 'actual_heard': heard,
                   'control': control, 'shadowing': is_shadowed(db, user_id)}
        source_hashes = {user_id: coaching.digest(user.text), reply_id: coaching.digest(reply.text),
                         **{m.id: coaching.digest(m.text) for m in previous}}
        revisions = {m.id:m.revision for m in [user, reply, *previous]}
    raw = analyze([{'role': 'system', 'content': OBSERVATION_RULES},
                   {'role': 'user', 'content': json.dumps(payload, ensure_ascii=False)}])
    if control:
        raw['evidence'] = []
    with SessionLocal() as db:
        # Model latency must not revive deleted/edited sources or cross accounts.
        for mid, fingerprint in source_hashes.items():
            msg = db.get(Message, mid)
            if (not msg or msg.deleted_at or msg.kind=='incomplete' or msg.revision != revisions[mid]
                    or coaching.digest(msg.text) != fingerprint):
                return
        coaching.store(db, ctx, reply_id, raw, heard, source_hashes)
        db.commit()


def schedule(user_id, reply_id, *, ctx=None, heard=None, control=False):
    from ..gap_learning.opportunities import complete_turn
    from ..gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        with SessionLocal() as db:
            complete_turn(db,user_id,reply_id)
            db.commit()
    if not coaching.enabled() or llm.is_mock():
        return
    # Preserve request-time date/scope even if completion/queueing crosses midnight.
    from dataclasses import replace
    with SessionLocal() as db:
        user = db.get(Message,user_id)
        if not user or user.deleted_at or user.kind=='incomplete':
            return
        ctx = replace(ctx,source_message_id=user.id,user_text=user.text) if ctx else coaching.request_context(user)
    key = (tenant.owner(), user_id)
    with _lock:
        if key in _pending or not _slots.acquire(blocking=False):
            return
        _pending.add(key)
    def run():
        try:
            observe(user_id, reply_id, ctx, heard, control)
        except Exception as error:
            log.warning('teaching_observation_failed type=%s', type(error).__name__)
        finally:
            with _lock:
                _pending.discard(key)
            _slots.release()
    try:
        _pool.submit(run)
    except Exception:
        with _lock:
            _pending.discard(key)
        _slots.release()
        log.warning('teaching_observation_not_scheduled')
