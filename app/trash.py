"""单条消息垃圾箱：账户内保存七天，正常会话关系不加载其中的消息。"""
import logging
import time
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select

from . import config, tenant
from .db import SessionLocal
from .models import Conversation, Encounter, Material, Message, ReviewAttempt
from .message_lock import editing

RETENTION = timedelta(days=7)
log = logging.getLogger(__name__)


def _invalidate(db, msg):
    from .gap_learning.evidence import invalidate_sources
    invalidate_sources(db, [msg.id], 'deleted' if msg.deleted_at else 'restore')
    conv = db.get(Conversation, msg.conversation_id)
    if conv:
        conv.summary = conv.summary_upto = None
        db.expire(conv, ['messages'])


def move(db, message_id):
    msg = db.get(Message, message_id)
    if msg is None:
        raise HTTPException(404, '消息不存在')
    with editing(msg.conversation_id):
        db.refresh(msg)
        return _move(db, msg)


def _move(db, msg):
    if msg is None or msg.role not in ('user', 'assistant'):
        raise HTTPException(404, '消息不存在')
    if msg.conversation.organize_status == 'running':
        raise HTTPException(409, '这段对话正在整理，完成后再移入垃圾箱')
    if msg.deleted_at is None:
        msg.deleted_at = datetime.now()
        _invalidate(db, msg)
        db.commit()
    return msg


def restore(db, message_id):
    purge_expired(db)
    msg = db.get(Message, message_id)
    if msg is None or msg.deleted_at is None:
        raise HTTPException(404, '消息已恢复或已超过七天')
    with editing(msg.conversation_id):
        db.refresh(msg)
        if msg.deleted_at is None:
            raise HTTPException(404, '消息已恢复或已超过七天')
        return _restore(db, msg)


def _restore(db, msg):
    if msg.conversation.organize_status == 'running':
        raise HTTPException(409, '这段对话正在整理，完成后再恢复')
    msg.deleted_at = None
    _invalidate(db, msg)
    db.commit()
    return msg


def _referenced_paths(db):
    # 包括尚在垃圾箱内的其他消息，不能误删仍可恢复的附件。
    paths = set()
    for msg in db.scalars(select(Message)):
        paths.update(p for p in [*msg.images, msg.audio_path] if p)
    for enc in db.scalars(select(Encounter)):
        paths.update(p for p in [enc.image_path, enc.audio_path, enc.clip_path] if p)
    paths.update(p for p in db.scalars(select(ReviewAttempt.audio_path)) if p)
    for mat in db.scalars(select(Material)):
        paths.update(mat.audio_chunks or [])
        paths.update(mat.images or [])
        if mat.listen and mat.listen.get('audio'):
            paths.add(mat.listen['audio'])
    return paths


def purge_expired(db, now=None):
    now = now or datetime.now()
    expired = list(db.scalars(select(Message).where(Message.deleted_at <= now-RETENTION)))
    if not expired:
        return 0
    paths = {p for msg in expired for p in [*msg.images, msg.audio_path] if p}
    from .tutor.audio import purge_message_audio
    paths.update(purge_message_audio(db,{msg.id for msg in expired}))
    for msg in expired:
        db.delete(msg)
    db.flush()
    used = _referenced_paths(db) if paths else set()
    db.commit()  # 删除成功后再清理独占附件；共享学习材料保留。
    root = config.UPLOAD_DIR.resolve()
    for name in paths-used:
        path = (root/name).resolve()
        if path.parent == root:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                log.warning('Could not remove an expired message attachment')
    return len(expired)


def sweep_accounts():
    if config.ACCOUNTS_ENABLED:
        from .accounts import account_ids
        for identity in account_ids():
            try:
                with tenant.scope(identity), SessionLocal() as db:
                    purge_expired(db)
            except Exception:
                log.exception('Account trash cleanup failed')
    else:
        with SessionLocal() as db:
            purge_expired(db)


def start_cleanup():
    # 与模型整理开关无关；mock 环境由测试显式驱动时间，不启动永久线程。
    if config.LLM_MODEL == 'mock':
        return
    def loop():
        while True:
            try:
                sweep_accounts()
            except Exception:
                log.exception('Trash cleanup failed')
            time.sleep(600)
    tenant.Thread(target=loop, daemon=True, name='message-trash-cleanup').start()
