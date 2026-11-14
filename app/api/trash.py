"""垃圾箱 API；身份和账户目录沿用应用中间件。"""
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import markers, trash
from ..db import get_db
from ..models import Message
from .. import message_rewrite
from pydantic import BaseModel, Field

router = APIRouter()


class RewriteIn(BaseModel):
    text: str = Field(max_length=20000)
    expected_text: str = Field(max_length=20000)
    revision: int = Field(default=0, ge=0)


@router.get('/api/messages/{message_id}/rewrite')
def rewrite_preview(message_id: int, db: Session = Depends(get_db)):
    from ..maintenance_rollout import enabled
    from ..serializers import message_out
    if not enabled(): raise HTTPException(404, 'Not Found')
    msg = db.get(Message, message_id)
    if not msg or msg.deleted_at: raise HTTPException(404, '原消息不存在')
    message_rewrite.pair(db, msg.id, msg.text, msg.revision)
    return {**message_out(msg), 'conversation_id':msg.conversation_id}


@router.post('/api/messages/{message_id}/rewrite')
def rewrite_message(message_id: int, body: RewriteIn, db: Session = Depends(get_db)):
    return message_rewrite.rewrite(db, message_id, body.text, body.expected_text, body.revision)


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
