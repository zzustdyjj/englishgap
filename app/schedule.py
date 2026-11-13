"""间隔复习：记忆模型（设计方案 v1 第 5.3 节）。

学习方式是主动回忆、带着真实情境，所以不用固定的 1→3→7→15→30 天，而是每条 GAP 记自己的：
- 稳定度 S（天）：大约多少天后回忆概率降到 90%；到这一天就该复习了
- 难度 D（1～10）：答错越多越难，稳定度涨得越慢

起点看当时怎么学的（主动问、追问并练对了的，稳定度高）；之后每次回忆按质量更新：
聊天中没人提示、自己用对了（最强证据）> 被问到直接答对 > 提示后才答对；答错或又犯了同样的错，稳定度大幅下降。
已解决：稳定度超过 90 天，或者在两天不同的对话里都自己用对了。
下面的数值都是初始猜测，积累足够的复习记录后要用真实数据校准。
"""

from datetime import datetime, timedelta

from .daily import day_key

TARGET_R = 0.9  # 回忆概率降到这里就该复习
INIT_STABILITY = {"practiced": 4.0, "asked": 2.0, "weak": 1.0}
GAIN = {"spontaneous": 3.5, "pass": 2.5, "hinted": 1.3}
SAME_DAY_GAIN = 0.2  # 同一天里再次想起来：只算一小部分（一天聊几次不会连跳几档）
FAIL_FACTOR = 0.3
MIN_STABILITY = 0.5
SOLVED_STABILITY = 90.0
SOLVED_USED_DAYS = 2
DEFAULT_DIFFICULTY = 5.0
SOLVE_STREAK = 6  # 界面上“连续答对”的参考数字
VERDICTS = {"pass", "partial", "fail"}
EVENTS = {"spontaneous", "pass", "hinted", "fail"}
_PRACTICED = {"提示下复述", "独立说出", "新场景用对"}


def initial_stability(gap) -> float:
    """当时是怎么学的：主动问、追问过并且当场练对了 4 天；问过 2 天；随口说错、没多聊 1 天。"""
    strong = [e for e in gap.encounters if e.strength == "strong"]
    if any(e.level in _PRACTICED for e in strong):
        return INIT_STABILITY["practiced"]
    if strong:
        return INIT_STABILITY["asked"]
    return INIT_STABILITY["weak"]


def retrievability(gap, now: datetime | None = None) -> float:
    """现在还记得的概率（估计）。没有记忆状态的旧卡片按到期时间算：到期了就是 0。"""
    now = now or datetime.now()
    if not gap.stability:
        return 0.0 if gap.due_at is None or gap.due_at <= now else 1.0
    since = gap.last_recall_at or gap.created_at or now
    days = max(0.0, (now - since).total_seconds() / 86400)
    return TARGET_R ** (days / gap.stability)


def is_due(gap, now: datetime | None = None) -> bool:
    return gap.status == "active" and (gap.due_at is None or gap.due_at <= (now or datetime.now()))


def reset(gap, now: datetime | None = None):
    """进入学习中：按当时怎么学的定起始稳定度，第一次复习在那之后。"""
    now = now or datetime.now()
    gap.step = 0
    gap.streak = 0
    gap.stability = initial_stability(gap)
    gap.difficulty = DEFAULT_DIFFICULTY
    gap.lapses = 0
    gap.used_days = []
    gap.last_recall_at = now
    gap.due_at = now + timedelta(days=gap.stability)


_SNAP_FIELDS = ("step", "streak", "status", "stability", "difficulty", "lapses")


def snapshot(gap) -> dict:
    snap = {k: getattr(gap, k) for k in _SNAP_FIELDS}
    snap["used_days"] = list(gap.used_days or [])
    for k in ("due_at", "last_recall_at", "last_reviewed_at"):
        v = getattr(gap, k)
        snap[k] = v.isoformat() if v else None
    return snap


def restore(gap, snap: dict):
    gap.step = snap["step"]
    gap.streak = snap["streak"]
    gap.status = snap["status"]
    gap.due_at = datetime.fromisoformat(snap["due_at"]) if snap["due_at"] else None
    if "stability" in snap:  # 记忆模型之前的快照没有这些
        gap.stability = snap["stability"]
        gap.difficulty = snap["difficulty"] if snap["difficulty"] is not None else DEFAULT_DIFFICULTY
        gap.lapses = snap["lapses"] or 0
        gap.used_days = list(snap.get("used_days") or [])
        for k in ("last_recall_at", "last_reviewed_at"):
            setattr(gap, k, datetime.fromisoformat(snap[k]) if snap.get(k) else None)


def event(gap, kind: str, now: datetime | None = None):
    """记一次回忆：spontaneous 聊天中自己用对 | pass 被问到直接答对 | hinted 提示后才答对 | fail 答错或又犯了。"""
    now = now or datetime.now()
    s = gap.stability or initial_stability(gap)
    d = gap.difficulty or DEFAULT_DIFFICULTY
    if kind == "fail":
        s = max(MIN_STABILITY, s * FAIL_FACTOR)
        d = min(10.0, d + 1.0)
        gap.lapses = (gap.lapses or 0) + 1
        gap.streak = 0
        gap.step = 0
    else:
        gain = 1 + (GAIN[kind] - 1) * (1.25 - 0.05 * d)  # 越难涨得越慢
        if gap.last_reviewed_at and day_key(gap.last_reviewed_at) == day_key(now):
            gain = 1 + (gain - 1) * SAME_DAY_GAIN
        s *= gain
        d = max(1.0, d - 0.3) if kind in ("spontaneous", "pass") else min(10.0, d + 0.2)
        gap.streak += 1
        gap.step += 1
        if kind == "spontaneous":
            gap.used_days = sorted(set(gap.used_days or []) | {day_key(now)})
    gap.stability, gap.difficulty = round(s, 3), round(d, 2)
    gap.last_recall_at = now
    gap.last_reviewed_at = now
    gap.due_at = now + timedelta(days=s)
    if kind != "fail" and (s >= SOLVED_STABILITY or len(gap.used_days or []) >= SOLVED_USED_DAYS):
        gap.status = "solved"


def apply(gap, verdict: str, now: datetime | None = None):
    """复习卡片的判定（pass / partial / fail）换算成一次回忆。"""
    event(gap, {"pass": "pass", "partial": "hinted"}.get(verdict, "fail"), now=now)


# ---------- 挑题 ----------

def _urgency(gap, now: datetime) -> float:
    strong = sum(1 for e in gap.encounters if e.strength == "strong")
    return (1 - retrievability(gap, now)) * (1 + 0.3 * min(strong, 3) + 0.2 * min(gap.lapses or 0, 5))


def pick(gaps, now: datetime | None = None, limit: int = 10) -> list:
    """专门复习挑哪些：到期的里面最快遗忘的优先（犯过多次、主动问过的加权），不同类别穿插，当天复习过的不再问。"""
    now = now or datetime.now()
    due = [g for g in gaps if is_due(g, now)
           and not (g.last_reviewed_at and day_key(g.last_reviewed_at) == day_key(now))]
    due.sort(key=lambda g: (-_urgency(g, now), g.id))
    by_cat: dict[str, list] = {}
    for g in due:
        by_cat.setdefault(g.category or "", []).append(g)
    out: list = []
    while len(out) < limit and any(by_cat.values()):
        # 每一轮从各类别各拿当前最急的一条，按急迫程度排好放进去：同一类不会连着问
        heads = sorted((lst.pop(0) for lst in by_cat.values() if lst), key=lambda g: (-_urgency(g, now), g.id))
        out.extend(heads[: limit - len(out)])
    return out
