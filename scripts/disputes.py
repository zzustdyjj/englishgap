"""审核“AI 判错了”的争议案例。

用法（在项目根目录）：
    .venv\\Scripts\\python scripts\\disputes.py              列出待审核的争议
    .venv\\Scripts\\python scripts\\disputes.py --all        列出全部争议（含已审核）
    .venv\\Scripts\\python scripts\\disputes.py --mark 3 5   把第 3、5 条标记为已审核

审核确认是 AI 判错的案例，整理后加入 app/judge_examples.json，格式如：
    {"GAP类型": "不会用", "回忆问题": "...", "作答": "...", "应判": "pass", "原因": "..."}
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal, init_db  # noqa: E402
from app.models import ReviewAttempt  # noqa: E402

VERDICT_NAMES = {"pass": "通过", "partial": "基本通过", "fail": "未通过"}


def main():
    parser = argparse.ArgumentParser(description="审核判卷争议案例")
    parser.add_argument("--all", action="store_true", help="包含已审核的")
    parser.add_argument("--mark", type=int, nargs="+", metavar="ID", help="标记为已审核")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        if args.mark:
            for attempt_id in args.mark:
                attempt = db.get(ReviewAttempt, attempt_id)
                if attempt and attempt.disputed:
                    attempt.dispute_reviewed = True
                    print(f"#{attempt_id} 已标记为已审核")
                else:
                    print(f"#{attempt_id} 不是争议案例，跳过")
            db.commit()
            return

        stmt = select(ReviewAttempt).where(ReviewAttempt.disputed.is_(True)).order_by(ReviewAttempt.id)
        if not args.all:
            stmt = stmt.where(ReviewAttempt.dispute_reviewed.is_(False))
        rows = db.scalars(stmt).all()
        if not rows:
            print("没有待审核的争议案例。")
        for r in rows:
            fb = r.feedback or {}
            print(f"#{r.id}  {r.created_at:%Y-%m-%d %H:%M}  {'[已审核]' if r.dispute_reviewed else ''}")
            print(f"  卡片：[{r.gap.gap_type}] {r.gap.recall_question}")
            print(f"  参考：{r.gap.unit.display}；{r.gap.answer}")
            print(f"  作答（{r.mode}）：{r.answer_text}")
            print(f"  AI 判：{VERDICT_NAMES.get(r.ai_verdict, r.ai_verdict)} —— {fb.get('comment', '')}")
            for issue in fb.get("issues") or []:
                print(f"        · {issue.get('point')}：{issue.get('note')}")
            print(f"  用户判：{VERDICT_NAMES.get(r.verdict, r.verdict)}  理由：{r.dispute_reason or '（未填）'}\n")


if __name__ == "__main__":
    main()
