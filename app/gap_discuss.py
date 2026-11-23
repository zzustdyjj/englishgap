"""从 GAP 库「继续聊」：围绕一个 GAP 开一段新会话。

整段会话里 Iris 都知道在聊哪个 GAP：卡片内容，加上原来那段对话里这个点附近的几句。
开场由 Iris 先说：回顾一下这个点，自然地引出话题。
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import daily, markers, taxonomy
from .models import Conversation, Gap, Message
from .serializers import _gap_card_out

BEFORE, AFTER = 3, 2  # 原对话里取这个点之前几句、之后几句
LINE_CHARS = 300


def start(db: Session, gap: Gap) -> Conversation:
    """每次都开一个新会话，名字就是这个 GAP，算在今天。"""
    card = card_of(gap)
    key = daily.day_key()
    conv = Conversation(day=key, title=(card["title"] or gap.unit.display)[:200], source="voice", auto_titled=True, gap_id=gap.id)
    db.add(conv)
    db.commit()
    return conv


def card_of(gap: Gap) -> dict:
    return _gap_card_out(gap, gap.category or taxonomy.guess_category(gap.unit.unit_type, gap.gap_type))


def _nearby(db: Session, message_id: int | None) -> list[Message]:
    """原对话里这句话前后的几句（只要用户和 Iris 说的话）。"""
    anchor = db.get(Message, message_id) if message_id else None
    if anchor is None:
        return []
    talk = select(Message).where(Message.conversation_id == anchor.conversation_id, Message.deleted_at.is_(None),
                                 Message.role.in_(("user", "assistant")))
    before = db.scalars(talk.where(Message.id < anchor.id).order_by(Message.id.desc()).limit(BEFORE)).all()
    after = db.scalars(talk.where(Message.id > anchor.id).order_by(Message.id).limit(AFTER)).all()
    return [*reversed(before), anchor, *after]


def _mention(db: Session, conv_id: int | None, display: str) -> int | None:
    """旧卡片没记原话是哪一句：在原对话里找最近一句提到它的用户消息。"""
    if not conv_id or not display:
        return None
    return db.scalar(select(Message.id).where(Message.conversation_id == conv_id, Message.role == "user",
                                              Message.deleted_at.is_(None), Message.text.ilike(f"%{display}%"))
                     .order_by(Message.id.desc()).limit(1))


def context_block(db: Session, conv: Conversation) -> str:
    """放进系统提示：这段会话围绕的 GAP。"""
    gap = db.get(Gap, conv.gap_id) if conv.gap_id else None
    if gap is None:
        return ""
    card = card_of(gap)
    episode = card.get("episode") or {}
    lines = [f"## 这段对话围绕学习者的一个 GAP\n学习者从 GAP 库点了「继续聊」，想围绕这一点接着聊。",
             f"GAP：{card['title']}（{card['category']}{' / ' + card['leaf'] if card.get('leaf') else ''}）"]
    if episode.get("intent"):
        lines.append(f"当时他想做什么：{episode['intent']}")
    if episode.get("fix"):
        lines.append(f"当时的更正：{episode['fix']}")
    if card.get("content"):
        lines.append(f"卡片内容：\n{card['content'][:1500]}")
    near = _nearby(db, card.get("message_id") or _mention(db, card.get("conversation_id"), gap.unit.display))
    if near:
        lines.append("原来那段对话里这一点附近的几句：")
        for m in near:
            text = markers.strip(m.text or "").strip().replace("\n", " ")[:LINE_CHARS]
            if text:
                lines.append(f"- {'学习者' if m.role == 'user' else 'Iris'}：{text}")
    lines.append("围绕这一点和他聊，帮他真正弄懂、用起来；他想往别处聊就跟着他。")
    return "\n\n" + "\n".join(lines)


OPENER = "（系统：学习者刚打开这段对话。请你先开口：简单回顾一下这个点，再自然地引出一个话题和他聊起来。）"
