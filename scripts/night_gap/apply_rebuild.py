"""Replace the account's GAP library with reviewed v3 rebuild reports. Run only after the user approves.

Backs up app.db next to itself first, removes every existing GAP (cards, encounters, review records),
imports each day's report, and records the day as organized so the nightly job does not redo it.

    python scripts/night_gap/apply_rebuild.py --reports=/path/to/reports --confirm
"""

import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main():
    args = dict(a.removeprefix("--").split("=", 1) for a in sys.argv[1:] if "=" in a)
    if "--confirm" not in sys.argv:
        sys.exit("refusing to replace the library without --confirm")
    from app import tenant
    from app.db import SessionLocal, init_db
    from app.gap_card_import import GapAgentDay
    from app.gap_episode_import import save_report
    from app.models import Encounter, Gap, GapCard, ReviewAttempt, Unit, UnitAlias
    from app.night_gap_scope import worker_settings

    _, data_dir, _ = worker_settings()
    database = data_dir / "app.db"
    backup = database.with_name(f"app.before-v3-{datetime.now():%Y%m%d-%H%M%S}.db")
    source = sqlite3.connect(database)
    target = sqlite3.connect(backup)
    source.backup(target)
    target.close()
    source.close()
    print("backup", backup)

    reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(args["reports"]).glob("*.json"))]
    with tenant.scope(__import__("os").getenv("ENGLISHGAP_NIGHT_ACCOUNT_ID") or "owner"):
        init_db()
        with SessionLocal() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            gap_ids = [g.id for g in db.query(Gap.id)]
            for model in (ReviewAttempt, Encounter, GapCard):
                db.query(model).filter(model.gap_id.in_(gap_ids)).delete(synchronize_session=False)
            existing = {row[0] for row in db.connection().exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("gap_learning_evidence", "gap_learning_state", "gap_review_controls",
                          "gap_review_opportunities"):
                if table in existing:
                    db.connection().exec_driver_sql(f"DELETE FROM {table}")
            db.query(Gap).delete(synchronize_session=False)
            db.query(UnitAlias).delete(synchronize_session=False)
            db.query(Unit).delete(synchronize_session=False)
            db.query(GapAgentDay).delete(synchronize_session=False)
            totals = {}
            for report in reports:
                if report["status"] == "complete":
                    totals[report["day"]] = save_report(db, report)
            db.commit()
    print(json.dumps(totals, ensure_ascii=False))


if __name__ == "__main__":
    main()
