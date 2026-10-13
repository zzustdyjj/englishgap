"""间隔复习规则。

- 通过：按 1 → 3 → 7 → 15 → 30 天推进，连续答对 +1；
  隔 30 天后再答对（连续答对 6 次：当天第一次 + 走完五档间隔）自动转为“已解决”
- 自评“想起来了”也算通过
- 基本通过：间隔不变，连续答对次数不变
- 未通过：回到 1 天（明天再出现），连续答对清零
到期时间按“天”计：今天复习，明天 0 点起即到期。
"""

from datetime import date, datetime, time, timedelta

INTERVALS = [1, 3, 7, 15, 30]
SOLVE_STREAK = len(INTERVALS) + 1
VERDICTS = {"pass", "partial", "fail"}


def _days_later(days: int) -> datetime:
    return datetime.combine(date.today() + timedelta(days=days), time.min)


def _interval(step: int) -> int:
    return INTERVALS[min(max(step, 0), len(INTERVALS) - 1)]


def is_due(gap, now: datetime | None = None) -> bool:
    return gap.status == "active" and (gap.due_at is None or gap.due_at <= (now or datetime.now()))


def reset(gap):
    """重新开始一轮：进入学习中时调用，立即到期。"""
    gap.step = 0
    gap.streak = 0
    gap.due_at = None


def snapshot(gap) -> dict:
    return {
        "step": gap.step,
        "streak": gap.streak,
        "status": gap.status,
        "due_at": gap.due_at.isoformat() if gap.due_at else None,
    }


def restore(gap, snap: dict):
    gap.step = snap["step"]
    gap.streak = snap["streak"]
    gap.status = snap["status"]
    gap.due_at = datetime.fromisoformat(snap["due_at"]) if snap["due_at"] else None


def apply(gap, verdict: str):
    if verdict == "pass":
        gap.streak += 1
        gap.due_at = _days_later(_interval(gap.step))
        gap.step = min(gap.step + 1, len(INTERVALS))  # step = 已走过的间隔档数
        if gap.streak >= SOLVE_STREAK:
            gap.status = "solved"
    elif verdict == "partial":
        gap.due_at = _days_later(_interval(gap.step - 1))
    else:
        gap.step = 0
        gap.streak = 0
        gap.due_at = _days_later(1)
    gap.last_reviewed_at = datetime.now()
