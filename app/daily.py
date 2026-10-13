"""一天一个会话：以凌晨 4 点（DAY_START_HOUR）为界，按日期命名。中途离开回来接着聊，第二天开新的。"""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Conversation


def day_key(now: datetime | None = None) -> str:
    """这个时刻属于哪一天：凌晨 4 点前算前一天。"""
    return ((now or datetime.now()) - timedelta(hours=config.DAY_START_HOUR)).date().isoformat()


def day_title(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month}月{d.day}日"


def day_of(conv: Conversation) -> str:
    """会话属于哪一天；旧的普通对话按创建时间算。"""
    return conv.day or day_key(conv.created_at)


def today(db: Session, now: datetime | None = None) -> Conversation:
    """今天的会话，没有就新建一个。"""
    key = day_key(now)
    conv = db.scalars(select(Conversation).where(Conversation.day == key).order_by(Conversation.id)).first()
    if conv is None:
        conv = Conversation(day=key, title=day_title(key), source="voice", auto_titled=True)
        db.add(conv)
        db.commit()
    return conv
