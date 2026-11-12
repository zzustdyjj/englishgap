"""对话里的复习，整理时统一判定：

- 织入聊天：AI 只在话题自然经过时，给学生制造用上某个旧 GAP 的机会（不告诉学生）。
  只挑能主动考的类型：不会用、说错写错、分不清（看不懂、听不出很难从对话里判断懂没懂）。
  学生自己用对了 = 最强的证据（spontaneous）；又犯了同样的错 = 没想起来。AI 刚说过、学生跟着说不算。
- 专门复习：学生说“考考我”，Iris 一条条问（回复开头带 [复习:编号]）。直接答对 / 提示后答对 / 没答对。
"""

import difflib
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import markers, schedule
from .models import Conversation, Encounter, Gap, Message, RecordBatch, ReviewAttempt, Unit

WEAVE_TYPES = ("不会用", "说错写错", "分不清")
MAX_TARGETS = 4
SOON_DAYS = 3  # 到期的不够时，补上几天内就到期的，用来强化
ECHO_TURNS = 2  # AI 最近几句里说过这个表达，学生跟着说不算


def targets(db: Session, conv: Conversation | None = None, now: datetime | None = None) -> list[Gap]:
    """这段对话可以顺带复习的 GAP：先挑已到期的（到期越久越先），不够再补快到期的。
    本段对话里刚记下的不挑（刚学过，马上考没有意义）。同一天里结果稳定。"""
    now = now or datetime.now()
    stmt = (select(Gap).join(Unit).where(Gap.status == "active", Gap.gap_type.in_(WEAVE_TYPES), Unit.ignored.is_(False)))
    if conv is not None and conv.id is not None:
        stmt = stmt.where(~Gap.id.in_(select(Encounter.gap_id).where(Encounter.conversation_id == conv.id)))
    gaps = db.scalars(stmt).all()
    due = sorted((g for g in gaps if schedule.is_due(g, now)), key=lambda g: (g.due_at or g.created_at, g.id))
    soon = sorted((g for g in gaps if not schedule.is_due(g, now) and g.due_at <= now + timedelta(days=SOON_DAYS)),
                  key=lambda g: (g.due_at, g.id))
    return (due + soon)[:MAX_TARGETS]


def _target_line(g: Gap, with_answer: bool = True) -> str:
    """一条复习目标。给聊天的 AI 看时（with_answer=False），“不会用”只给情境不给答案：
    它不知道目标表达是什么，也就不会抢先说出来、教出来；判卷时才给答案。"""
    answer = re.sub(r"\s+", " ", g.answer or "").strip()[:80]
    if g.gap_type == "不会用":
        return f"[不会用] {g.recall_question}" + (f" → {answer or g.unit.display}" if with_answer else "")
    return f"[{g.gap_type}] {g.unit.display}：{answer}"


def rules(gaps: list[Gap]) -> str:
    if not gaps:
        return ""
    lines = "\n".join(f"- {_target_line(g, with_answer=False)}" for g in gaps)
    return f"""

## 顺带复习（不要告诉学生）
和学生正常聊天是这段对话的本意。下面是他以前卡住过的地方，只在话题自然走到附近时，顺势给他一个自己用上的机会。
- 不要为了它们转换话题或硬塞，整段对话一条都用不上也完全没关系；一次回复最多照顾一条。
- 制造机会的办法是用朴素的话问一个问题，让他回答时需要表达那个意思或用到那个语法。问的时候要绕开这个意思本身的地道说法，留给他自己说。例如目标是“想说‘我被放鸽子了’”，就问“Did your friend show up in the end?”，而不是“Did he stand you up?”。
- 他说出来之前，你的话里不要出现这个意思的地道说法；不要教、不要提示他该怎么说，不要加粗或强调任何说法，也不要提到“复习”。
- 他说完以后（不管用没用上），你再自然地用地道说法接话就可以了，让他听到。
- 他用对了就自然接话，不要表扬或点破；用错了也不要指出（系统会标在他的原句上）。
{lines}"""


def drilled_ids(pending: list[Message]) -> list[int]:
    """这次新消息里，Iris 专门复习问到的 GAP（回复开头的 [复习:编号]）。"""
    ids: list[int] = []
    for m in pending:
        if m.role == "assistant":
            ids += [i for i in markers.review_ids(m.text) if i not in ids]
    return ids


def judge_list(db: Session, conv: Conversation, candidates: list[Unit], drill_ids: list[int] | None = None) -> list[Gap]:
    """记录时要判断的 GAP：专门复习问到的，这段对话的复习目标，加上对话里提到的单元下能主动考的 GAP（学生可能自己用上了）。"""
    out = {}
    for gid in drill_ids or []:
        g = db.get(Gap, gid)
        if g is not None and g.status == "active":
            out[g.id] = g
    for g in targets(db, conv):
        out.setdefault(g.id, g)
    unit_ids = [u.id for u in candidates]
    if unit_ids:
        here = select(Encounter.gap_id).where(Encounter.conversation_id == conv.id)  # 这段对话里学的，不算“用上了”
        for g in db.scalars(select(Gap).where(Gap.unit_id.in_(unit_ids), Gap.status == "active",
                                              Gap.gap_type.in_(WEAVE_TYPES), ~Gap.id.in_(here))):
            out.setdefault(g.id, g)
    return list(out.values())


def prompt_block(gaps: list[Gap], drill_ids: list[int] | None = None) -> str:
    drill = set(drill_ids or [])
    lines = "\n".join(f"- gap_id={g.id}{'（专门复习问到了）' if g.id in drill else ''} {_target_line(g)}" for g in gaps)
    return f"【学生以前的 GAP，判断这次新消息里的复习结果】\n{lines}"


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z一-鿿]+", " ", (s or "").lower()).strip()


_STOP = {"i", "m", "s", "re", "ve", "d", "ll", "you", "he", "she", "it", "we", "they", "my", "your", "the", "a", "an",
         "to", "of", "be", "is", "am", "are", "was", "sb", "sth", "someone", "something", "with", "on", "in", "at"}


def _keywords(phrase: str) -> set[str]:
    """表达的关键词，取词根部分（去掉词尾 2 个字母，至少留 4 个）：splitting 也算 split，bills 也算 bill。"""
    words = set(_norm(phrase).split()) - _STOP
    return {w[:max(4, len(w) - 2)] for w in words if len(w) >= 3}


def _said(stems: set[str], text: str) -> bool:
    words = _norm(text).split()
    return all(any(w.startswith(s) for w in words) for s in stems)


def _echoed(gap: Gap, user_msg: Message, messages: list[Message]) -> bool:
    """学生这句之前，AI 最近几句里已经说过这个表达（关键词都出现了）：学生是跟着说，不算自己想到。
    如 I'm swamped 看 swamped，split the bill 看 split 和 bill，borrow / lend 任一个出现就算。"""
    if gap.gap_type == "说错写错":
        return False
    alts = [k for k in (_keywords(x) for x in re.split(r"\s*/\s*", gap.unit.display)) if k]
    before = [m for m in messages if m.id < user_msg.id and m.role == "assistant"][-ECHO_TURNS:]
    return any(_said(k, m.text) for m in before for k in alts)


def _find_message(quote: str, pending: list[Message]) -> Message | None:
    """模型引用的学生原话在哪条消息里；对不上就不判（宁可漏记，不要记错）。"""
    q = _norm(quote)
    if not q:
        return None
    users = [m for m in pending if m.role == "user" and m.text]
    exact = next((m for m in users if q in _norm(m.text)), None)
    if exact is not None:
        return exact
    score = lambda m: difflib.SequenceMatcher(None, q, _norm(m.text), autojunk=False).find_longest_match().size / len(q)  # noqa: E731
    best = max(users, key=score, default=None)
    return best if best is not None and score(best) >= 0.6 else None


_DRILL = {"pass": ("pass", "pass"), "hinted": ("hinted", "partial"), "fail": ("fail", "fail")}  # 结果 → (记忆事件, 判定)
_CHAT = {"pass": ("spontaneous", "pass"), "fail": ("fail", "fail")}


def apply_reviews(db: Session, conv: Conversation, batch: RecordBatch, reviews: list, gaps: list[Gap],
                  pending: list[Message], results: list[dict], drill_ids: list[int] | None = None) -> list[dict]:
    """把模型判出的复习结果记下来，更新记忆状态：
    - 专门复习（drill）：直接答对 / 提示后答对 / 没答对
    - 织入聊天（chat）：自己用对了是最强的证据；又犯了同样的错算没想起来（纠错要在那句上标出了问题才算）
    结果并进本次记录的 results；作答前的进度存进 batch.before，撤销记录时恢复。"""
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        from .gap_learning.recording import apply_reviews as apply_learning
        return apply_learning(db, conv, batch, reviews, gaps, pending, results)
    by_id = {g.id: g for g in gaps}
    drill = set(drill_ids or [])
    before = dict(batch.before or {})
    done: set[int] = set()
    touched = {x["gap_id"] for x in results if not x.get("review")}  # 这次又记了一次的（已经按没想起来处理了）
    for r in reviews if isinstance(reviews, list) else []:
        if not isinstance(r, dict):
            continue
        gap = by_id.get(r.get("gap_id")) if isinstance(r.get("gap_id"), int) else None
        if gap is None or gap.id in done or gap.status != "active":
            continue
        kind = "drill" if gap.id in drill and r.get("kind") != "chat" else "chat"
        table = _DRILL if kind == "drill" else _CHAT
        result = r.get("result")
        if result not in table:
            continue
        quote = str(r.get("quote") or "").strip()[:500]
        msg = _find_message(quote, pending)
        if msg is None:
            continue
        from .tutor.evidence import is_shadowed
        if is_shadowed(db, msg.id):
            continue
        if kind == "chat":
            if result == "pass" and _echoed(gap, msg, conv.messages):
                continue
            if result == "fail" and (gap.id in touched or not (msg.correction or {}).get("edits")):
                continue  # 纠错没在这句上标出问题：多半只是没用上、换了别的说法，不算用错
        done.add(gap.id)
        snap = schedule.snapshot(gap)
        before.setdefault(str(gap.id), snap)
        event, verdict = table[result]
        schedule.event(gap, event)
        gap.review_count += 1
        db.add(ReviewAttempt(gap_id=gap.id, mode=kind, answer_text=quote or msg.text, verdict=verdict,
                             ai_verdict=verdict, feedback={"comment": str(r.get("note") or "")[:300]}, before=snap,
                             record_batch_id=batch.id, conversation_id=conv.id))
        entry = next((x for x in results if x["gap_id"] == gap.id), None)
        if entry is None:
            entry = {"gap_id": gap.id, "unit": gap.unit.display, "gap_type": gap.gap_type,
                     "is_new": False, "upgraded": False, "merged": False}
            results.append(entry)
        entry.update(review=verdict, status=gap.status, due_at=gap.due_at.isoformat() if gap.due_at else None)
    batch.before = before
    batch.results = list(results)
    return results
