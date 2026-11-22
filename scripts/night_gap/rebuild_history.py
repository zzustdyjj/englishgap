"""Re-organize every past learning day with the v3 organizer, read-only, into one report per day.

Nothing is written to the database. Review the reports (preview_rebuild.py), then apply them with
apply_rebuild.py.

    python scripts/night_gap/rebuild_history.py --out=/path/to/reports [--workers=3] [--model=qwen4-max]
"""

import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gap_episodes  # noqa: E402


def learning_days(data_dir: Path):
    db = sqlite3.connect((data_dir / "app.db").as_uri() + "?mode=ro", uri=True)
    stamps = [row[0] for row in db.execute(
        "SELECT created_at FROM messages WHERE role='user' AND deleted_at IS NULL")]
    db.close()
    days = set()
    for stamp in stamps:
        moment = datetime.fromisoformat(str(stamp)[:19])
        days.add((moment - timedelta(hours=4)).date().isoformat())
    today = (datetime.now() - timedelta(hours=4)).date().isoformat()
    return sorted(day for day in days if day < today)


def main():
    args = dict(a.removeprefix("--").split("=", 1) for a in sys.argv[1:] if "=" in a)
    if "data" in args:
        data_dir = Path(args["data"])
    else:
        from app.night_gap_scope import worker_settings
        _, data_dir, _ = worker_settings()
    out = Path(args["out"])
    out.mkdir(parents=True, exist_ok=True)
    model = args.get("model", gap_episodes.DEFAULT_MODEL)

    def run(day):
        target = out / f"{day}.json"
        if target.exists():
            return day, "kept"
        for attempt in range(3):
            try:
                report = gap_episodes.organize(day, data_dir, model)
                target.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
                cards = sum(len(e["cards"]) for e in report["episodes"])
                return day, f"{report['status']} {cards} cards, unaccounted {report.get('unaccounted_user_ids')}"
            except Exception as exc:  # retried, then reported
                error = f"{type(exc).__name__}: {str(exc)[:200]}"
        return day, "failed " + error

    with ThreadPoolExecutor(int(args.get("workers", 3))) as pool:
        for day, outcome in pool.map(run, learning_days(data_dir)):
            print(day, outcome, flush=True)


if __name__ == "__main__":
    main()
