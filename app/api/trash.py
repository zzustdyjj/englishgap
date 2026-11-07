"""垃圾箱 API；身份和账户目录沿用应用中间件。"""
from datetime import datetime
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import markers, trash
from ..db import get_db
from ..models import Message

router = APIRouter()


def entry(msg):
    expires = msg.deleted_at + trash.RETENTION
    return dict(id=msg.id, conversation_id=msg.conversation_id, role=msg.role,
                text=markers.strip(msg.text) if msg.role == 'assistant' else msg.text,
                image_urls=[f'/uploads/{p}' for p in msg.images],
                audio_url=f'/uploads/{msg.audio_path}' if msg.audio_path else None,
                created_at=msg.created_at.isoformat(), deleted_at=msg.deleted_at.isoformat(),
                expires_at=expires.isoformat(), remaining_seconds=max(0, (expires-datetime.now()).total_seconds()))


@router.post('/api/messages/{message_id}/trash')
def move_message(message_id: int, db: Session = Depends(get_db)):
    return entry(trash.move(db, message_id))


@router.get('/api/trash')
def list_trash(db: Session = Depends(get_db)):
    trash.purge_expired(db)
    messages = db.scalars(select(Message).where(Message.deleted_at.is_not(None))
                          .order_by(Message.deleted_at.desc(), Message.id.desc()))
    return {'messages': [entry(msg) for msg in messages]}


@router.post('/api/trash/{message_id}/restore')
def restore_message(message_id: int, db: Session = Depends(get_db)):
    msg = trash.restore(db, message_id)
    return {'id': msg.id, 'conversation_id': msg.conversation_id}
