"""把旧结构（gaps 表 + occurrences 表）迁移到三层结构（units → gaps → encounters）。

旧的每条 GAP 变成“一个单元 + 一个 GAP”，旧的遇见变成遭遇；GAP 的 id 保持不变，复习记录转为复习作答。
迁移前自动备份数据库文件。
"""

import json
import shutil
from datetime import datetime

from sqlalchemy import Connection

from . import config

KIND_TO_TYPE = {"单词": "word", "词块": "chunk", "表达": "expression", "语法": "grammar", "发音": "pronunciation"}


def needs_migration(conn: Connection) -> bool:
    tables = {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}
    return "occurrences" in tables and "encounters" not in tables


def backup():
    if config.DB_PATH.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(config.DB_PATH, config.DB_PATH.with_name(f"app.db.bak-{stamp}"))


def rename_legacy(conn: Connection):
    for table in ("gaps", "occurrences", "review_events"):
        conn.exec_driver_sql(f"ALTER TABLE {table} RENAME TO legacy_{table}")
    # 旧 gaps 表上的索引名会和新表冲突，先删掉
    conn.exec_driver_sql("DROP INDEX IF EXISTS ix_gaps_norm_key")


def _guess_gap_type(skills: list, occs: list[dict]) -> str:
    if skills and skills[0] == "听":
        return "听不出"
    if any((o["question"] or "").startswith("想表达") for o in occs):
        return "不会用"
    if any(o["error"] for o in occs):
        return "说错写错"
    return "看不懂"


def copy_legacy(conn: Connection):
    rows = lambda sql: [dict(r._mapping) for r in conn.exec_driver_sql(sql)]  # noqa: E731
    gaps = rows("SELECT * FROM legacy_gaps ORDER BY id")
    occs = rows("SELECT * FROM legacy_occurrences ORDER BY id")
    unit_ids: dict[str, int] = {}

    for g in gaps:
        key = g["norm_key"] or g["anchor_text"].lower()
        if key not in unit_ids:
            conn.exec_driver_sql(
                "INSERT INTO units (unit_type, key, display, note, ignored, created_at, updated_at) VALUES (?, ?, ?, ?, 0, ?, ?)",
                (KIND_TO_TYPE.get(g["kind"], "expression"), key, g["anchor_text"], "", g["created_at"], g["updated_at"]),
            )
            unit_ids[key] = conn.exec_driver_sql("SELECT last_insert_rowid()").scalar()

        mine = [o for o in occs if o["gap_id"] == g["id"]]
        skills = json.loads(g["skills"] or "[]")
        latest_q = next((o["question"] for o in reversed(mine) if o["question"]), "")
        conn.exec_driver_sql(
            "INSERT INTO gaps (id, unit_id, gap_type, skills, recall_question, answer, status, created_at, updated_at,"
            " last_reviewed_at, review_count, step, streak) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0)",
            (g["id"], unit_ids[key], _guess_gap_type(skills, mine), json.dumps(skills, ensure_ascii=False),
             latest_q or f"{g['anchor_text']} 是什么意思 / 怎么用？", g["core_note"], g["status"],
             g["created_at"], g["updated_at"], g["last_reviewed_at"], g["review_count"]),
        )
        for o in mine:
            attempts = []
            if o["user_attempt"]:
                errors = [{"point": "其他:迁移", "note": o["error"]}] if o["error"] else []
                attempts.append({"text": o["user_attempt"], "errors": errors})
            conn.exec_driver_sql(
                "INSERT INTO encounters (gap_id, conversation_id, record_batch_id, strength, evidence_kind, scene,"
                " question, attempts, clarified, level, image_path, audio_path, created_at)"
                " VALUES (?, ?, ?, 'strong', '迁移', ?, ?, ?, ?, ?, ?, ?, ?)",
                (g["id"], o["conversation_id"], o["record_batch_id"], o["scene"], o["question"],
                 json.dumps(attempts, ensure_ascii=False), o["clarified"], o["evidence"],
                 o["image_path"], o.get("audio_path"), o["created_at"]),
            )

    _copy_review_rows(conn, "legacy_review_events")
    for table in ("legacy_occurrences", "legacy_review_events", "legacy_gaps"):
        conn.exec_driver_sql(f"DROP TABLE {table}")


# 旧复习记录（review_events：remembered / forgot / solved）→ 复习作答（review_attempts）
_RESULT_TO_VERDICT = {"remembered": ("self", "pass"), "forgot": ("self", "fail"), "solved": ("manual", "solved")}


def _copy_review_rows(conn: Connection, table: str):
    for r in conn.exec_driver_sql(f"SELECT gap_id, result, created_at FROM {table} ORDER BY id").all():
        mode, verdict = _RESULT_TO_VERDICT.get(r[1], ("self", "fail"))
        conn.exec_driver_sql(
            "INSERT INTO review_attempts (gap_id, mode, verdict, disputed, dispute_reviewed, created_at)"
            " VALUES (?, ?, ?, 0, 0, ?)",
            (r[0], mode, verdict, r[2]),
        )


def move_review_events(conn: Connection):
    _copy_review_rows(conn, "review_events")
    conn.exec_driver_sql("DROP TABLE review_events")
