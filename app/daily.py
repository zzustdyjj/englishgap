"""会话和「一天」：以凌晨 4 点（DAY_START_HOUR）为界。

每天第一次打开，接上当天的会话（没有就建一个，标题是日期）；当天还可以再新建会话、给会话改名，
也可以点开以前的会话接着聊。整理按消息说的那天算，不按会话算。
"""

from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .models import Conversation, Message


def day_key(now: datetime | None = None) -> str:
    """这个时刻属于哪一天：凌晨 4 点前算前一天。"""
    return ((now or datetime.now()) - timedelta(hours=config.DAY_START_HOUR)).date().isoformat()


def day_start(now: datetime | None = None) -> datetime:
    """今天（按 4 点为界）从什么时候开始。"""
    return datetime.combine(date.fromisoformat(day_key(now)), datetime.min.time()) + timedelta(hours=config.DAY_START_HOUR)


def day_title(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.month}月{d.day}日"


def day_of(conv: Conversation) -> str:
    """会话属于哪一天；旧的普通对话按创建时间算。"""
    return conv.day or day_key(conv.created_at)


def _spoken():
    return select(Message.conversation_id).where(Message.role.in_(("user", "assistant")), Message.deleted_at.is_(None))


def today(db: Session, now: datetime | None = None, prefer: int | None = None) -> Conversation:
    """现在该接上的会话：
    1. 今天打开 App 后自己点开、或新建的那个（prefer，前端只在同一天里带上）；
    2. 否则，今天说过话的会话里最近说过话的那个；
    3. 否则，今天的日期会话，没有就新建。"""
    if prefer is not None and (conv := db.get(Conversation, prefer)) is not None:
        return conv
    latest = db.scalar(select(Message.conversation_id)
                       .where(Message.role.in_(("user", "assistant")), Message.deleted_at.is_(None),
                              Message.created_at >= day_start(now))
                       .order_by(Message.id.desc()).limit(1))
    if latest is not None and (conv := db.get(Conversation, latest)) is not None:
        return conv
    key = day_key(now)
    conv = db.scalars(select(Conversation).where(Conversation.day == key).order_by(Conversation.id)).first()
    if conv is None:
        conv = Conversation(day=key, title=day_title(key), source="voice", auto_titled=True)
        db.add(conv)
        db.commit()
    return conv


def new_session(db: Session, now: datetime | None = None, title: str | None = None) -> Conversation:
    """手动新建一个会话：算在今天。没起名字就叫「11月23日 (2)」这样。
    今天已经有一个还没说过话的空会话（又没指定名字）时，直接用它，不堆空会话。"""
    key = day_key(now)
    mine = db.scalars(select(Conversation).where(Conversation.day == key).order_by(Conversation.id)).all()
    spoken = set(db.scalars(_spoken().where(Message.conversation_id.in_([c.id for c in mine])))) if mine else set()
    empty = next((c for c in mine if c.id not in spoken and not c.messages), None)
    name = (title or "").strip()[:200]
    if empty is not None:
        if name:
            empty.title = name
            db.commit()
        return empty
    n = len(mine) + 1
    conv = Conversation(day=key, title=name or (day_title(key) if n == 1 else f"{day_title(key)} ({n})"),
                        source="voice", auto_titled=True)
    db.add(conv)
    db.commit()
    return conv


def last_active(db: Session, conv_ids: list[int]) -> dict[int, datetime]:
    if not conv_ids:
        return {}
    rows = db.execute(select(Message.conversation_id, func.max(Message.created_at))
                      .where(Message.conversation_id.in_(conv_ids), Message.role.in_(("user", "assistant")),
                             Message.deleted_at.is_(None))
                      .group_by(Message.conversation_id)).all()
    return {cid: at for cid, at in rows}
