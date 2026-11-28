"""长期记忆（设计方案 v1 第 7 节）：

- agent：Iris 的人设和教学原则，用户可以改（初稿在 agent_default.md）
- profile_user：用户自己写的画像，AI 不会改动
- profile_ai：AI 观察到的画像，每次会话整理完由整理模型更新，约 500 字

每次修改都存一版（每份最多 30 版），可以退回。每次对话开始时，三份都放进 Iris 的系统提示词。
一天聊得太长时，较早的部分压缩成摘要（compact），Iris 只读摘要 + 最近的原话。
"""

from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, llm, organize
from .db import SessionLocal
from .models import Conversation, MemoryDoc, MemoryVersion, Message
from .prompts import PROFILE_SYSTEM, SUMMARY_SYSTEM

KEYS = ("agent", "profile_user", "profile_ai")
MAX_VERSIONS = 30
PROFILE_MAX_CHARS = 800  # “AI 观察到的”上限（约 500 字，留点余量）
DEFAULT_AGENT = (Path(__file__).with_name("agent_default.md")).read_text(encoding="utf-8")
# 2026-11-28 以前的默认人设（含已下线的复习、结束暗号）。原样存过它的用户，读出来换成新的默认。
_OLD_DEFAULT_AGENT = (Path(__file__).with_name("agent_default_v1.md")).read_text(encoding="utf-8").strip()

# 长会话压缩：没压缩的消息超过 COMPACT_AT 条时，把较早的压成摘要，只留最近 KEEP_RECENT 条原话
COMPACT_AT = 80
KEEP_RECENT = 40


def get(db: Session, key: str) -> str:
    doc = db.get(MemoryDoc, key)
    if doc is None:
        return DEFAULT_AGENT if key == "agent" else ""
    if key == "agent" and doc.content.strip() == _OLD_DEFAULT_AGENT:
        return DEFAULT_AGENT
    return doc.content


def save(db: Session, key: str, content: str, source: str = "user") -> MemoryDoc:
    content = (content or "").strip()
    if key == "profile_ai":
        content = content[:PROFILE_MAX_CHARS]
    doc = db.get(MemoryDoc, key)
    if doc is None:
        doc = MemoryDoc(key=key)
        db.add(doc)
    doc.content, doc.updated_at = content, datetime.now()
    db.add(MemoryVersion(key=key, content=content, source=source))
    db.flush()
    old = db.scalars(select(MemoryVersion).where(MemoryVersion.key == key)
                     .order_by(MemoryVersion.id.desc()).offset(MAX_VERSIONS)).all()
    for v in old:
        db.delete(v)
    return doc


def versions(db: Session, key: str) -> list[MemoryVersion]:
    return list(db.scalars(select(MemoryVersion).where(MemoryVersion.key == key).order_by(MemoryVersion.id.desc())))


def context_block(db: Session) -> str:
    """放进 Iris 系统提示词的长期记忆。"""
    agent = get(db, "agent").strip() or DEFAULT_AGENT
    mine, seen = get(db, "profile_user").strip(), get(db, "profile_ai").strip()
    about = ""
    if mine or seen:
        about = "\n\n# 关于用户\n"
        if mine:
            about += f"## 用户自己写的\n{mine}\n"
        if seen:
            about += f"## 你之前观察到的\n{seen}\n"
    return f"\n\n# 你的人设和教学原则（以这里为准）\n{agent}{about}"


# ---------- 整理完更新画像 ----------

def _transcript(msgs: list[Message], limit: int = 12000) -> str:
    lines = [f"{'用户' if m.role == 'user' else 'Iris'}：{m.text}" for m in msgs if m.role in ("user", "assistant") and m.text]
    return "\n".join(lines)[-limit:]


@organize.after_organize
def update_profile(db: Session, conv: Conversation, results: list[dict]):
    """会话整理完：让整理模型读这次新整理的对话和记下的 GAP，更新“AI 观察到的”画像。"""
    batch_ids = {m.record_batch_id for m in conv.messages if m.record_batch_id}
    if not batch_ids:
        return
    latest = max(batch_ids)
    msgs = [m for m in conv.messages if m.record_batch_id == latest]
    if not any(m.role == "user" for m in msgs):
        return
    gaps = "\n".join(f"- [{r.get('category') or ''}·{r.get('label') or ''}] {r.get('unit')}"
                     + ("（复习：" + r["review"] + "）" if r.get("review") else "") for r in results) or "（这次没有记下 GAP）"
    prompt = (f"## 用户自己写的画像（只读，不要重复写进你的输出）\n{get(db, 'profile_user') or '（空）'}\n\n"
              f"## 你之前观察到的画像\n{get(db, 'profile_ai') or '（空，这是第一次）'}\n\n"
              f"## 这次新的对话\n{_transcript(msgs)}\n\n## 这次整理出的 GAP 和复习结果\n{gaps}")
    text = llm.complete([{"role": "system", "content": PROFILE_SYSTEM}, {"role": "user", "content": prompt}],
                        model=config.ORGANIZE_MODEL)
    profile = (llm.parse_json(text).get("profile") or "").strip()
    if profile and profile != get(db, "profile_ai").strip():
        save(db, "profile_ai", profile, source="ai")


# ---------- 长会话压缩 ----------

def visible_messages(conv: Conversation) -> list[Message]:
    """Iris 能看到原话的部分：摘要之后的消息。"""
    from .voice_intent_rollout import learning_allowed
    return [m for m in conv.messages if learning_allowed(m)
            and (conv.summary_upto is None or m.id > conv.summary_upto)]


def needs_compact(conv: Conversation) -> bool:
    return sum(1 for m in visible_messages(conv) if m.role in ("user", "assistant")) > COMPACT_AT


def compact(conv_id: int):
    """把较早的部分压成摘要（和以前的摘要合在一起），只留最近 KEEP_RECENT 条原话。"""
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        if conv is None or not needs_compact(conv):
            return
        talk = [m for m in visible_messages(conv) if m.role in ("user", "assistant")]
        older = talk[:-KEEP_RECENT]
        source_ids = [m.id for m in conv.messages]
        source_revisions = [m.revision for m in conv.messages]
        prompt = (f"## 之前的摘要\n{conv.summary or '（没有）'}\n\n## 接下来的对话\n{_transcript(older, 30000)}")
        try:
            summary = llm.complete([{"role": "system", "content": SUMMARY_SYSTEM}, {"role": "user", "content": prompt}])
        except llm.LLMError:
            return  # 下一轮再试；没压缩只是上下文长一点
        upto = older[-1].id
        db.expire_all()
        if [m.id for m in conv.messages][:len(source_ids)] != source_ids:
            return  # 模型生成摘要期间有人移入/恢复消息，不能把旧内容重新写回来。
        if [m.revision for m in conv.messages][:len(source_ids)] != source_revisions:
            return  # 原位重写保留 ID，旧摘要也必须作废。
        conv.summary, conv.summary_upto = summary.strip()[:4000], upto
        db.commit()
