from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from threading import RLock

from . import config

_engines = {}
_engine_lock = RLock()


def get_engine():
    path = str(config.DB_PATH)
    with _engine_lock:
        if path not in _engines:
            config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            _engines[path] = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 30})
        return _engines[path]


def SessionLocal():
    return sessionmaker(bind=get_engine(), expire_on_commit=False)()


class Base(DeclarativeBase):
    pass


# 已有数据库升级时需要补上的列：(表, 列, 类型)
_ADDED_COLUMNS = [
    ("messages", "learning_note", "JSON"),
    ("messages", "revision", "INTEGER NOT NULL DEFAULT 0"),
    ("encounters", "source_records", "JSON"),
    ("review_attempts", "source_message_id", "INTEGER"),
    ("messages", "deleted_at", "DATETIME"),
    ("messages", "audio_path", "VARCHAR(300)"),
    ("occurrences", "audio_path", "VARCHAR(300)"),
    ("gaps", "step", "INTEGER NOT NULL DEFAULT 0"),
    ("gaps", "due_at", "DATETIME"),
    ("gaps", "streak", "INTEGER NOT NULL DEFAULT 0"),
    ("units", "ignored", "BOOLEAN NOT NULL DEFAULT 0"),
    ("conversations", "auto_titled", "BOOLEAN NOT NULL DEFAULT 0"),
    ("conversations", "gap_id", "INTEGER"),
    ("conversations", "short_title", "VARCHAR(40)"),
    ("conversations", "short_title_n", "INTEGER NOT NULL DEFAULT 0"),
    ("record_batches", "results", "JSON"),
    ("record_batches", "before", "JSON"),
    ("messages", "misheard", "BOOLEAN NOT NULL DEFAULT 0"),
    ("conversations", "material_id", "INTEGER"),
    ("encounters", "material_id", "INTEGER"),
    ("encounters", "material_seg", "INTEGER"),
    ("messages", "material_id", "INTEGER"),
    ("messages", "correction", "JSON"),
    ("encounters", "clip_path", "VARCHAR(300)"),
    ("materials", "word_times", "JSON"),
    ("materials", "listen", "JSON"),
    ("messages", "more_images", "JSON"),
    ("messages", "material_mode", "VARCHAR(10)"),
    ("materials", "images", "JSON"),
    ("materials", "filename", "VARCHAR(255)"),
    ("materials", "tokens", "INTEGER"),
    ("materials", "group_key", "VARCHAR(40)"),
    ("materials", "part_no", "INTEGER"),
    ("materials", "part_total", "INTEGER"),
    ("materials", "part_label", "VARCHAR(120)"),
    ("units", "extra", "TEXT NOT NULL DEFAULT ''"),
    ("messages", "kind", "VARCHAR(10)"),
    ("review_attempts", "record_batch_id", "INTEGER"),
    ("review_attempts", "conversation_id", "INTEGER"),
    ("conversations", "day", "VARCHAR(10)"),
    ("conversations", "organize_status", "VARCHAR(20) NOT NULL DEFAULT ''"),
    ("conversations", "organize_error", "TEXT"),
    ("conversations", "organized_at", "DATETIME"),
    ("conversations", "summary", "TEXT"),
    ("conversations", "summary_upto", "INTEGER"),
    ("messages", "image_text", "TEXT"),
    ("messages", "material_refs", "JSON"),
    ("gaps", "category", "VARCHAR(10) NOT NULL DEFAULT ''"),
    ("gaps", "label", "VARCHAR(10) NOT NULL DEFAULT ''"),
    ("gaps", "stability", "FLOAT"),
    ("gaps", "difficulty", "FLOAT NOT NULL DEFAULT 5.0"),
    ("gaps", "last_recall_at", "DATETIME"),
    ("gaps", "lapses", "INTEGER NOT NULL DEFAULT 0"),
    ("gaps", "used_days", "JSON"),
    ("gap_cards", "leaf", "VARCHAR(200) NOT NULL DEFAULT ''"),
    ("gap_cards", "direction", "VARCHAR(10) NOT NULL DEFAULT ''"),
    ("gap_cards", "role", "VARCHAR(10) NOT NULL DEFAULT ''"),
    ("gap_cards", "episode", "JSON"),
]


def _tables(conn) -> set[str]:
    return {r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'")}


def init_db():
    from . import migrate, models  # noqa: F401  注册所有表
    from .tutor import models as tutor_models  # noqa: F401
    from .tutor import coaching_models  # noqa: F401
    from .gap_learning import models as gap_learning_models  # noqa: F401
    from . import gap_card_import  # noqa: F401
    from . import message_rewrite  # noqa: F401
    engine = get_engine()

    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        tables = _tables(conn)
        for table, column, type_ in _ADDED_COLUMNS:
            if table not in tables:
                continue
            existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if column not in existing:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {type_}")
        need_migration = migrate.needs_migration(conn)

    if need_migration:
        with engine.connect() as conn:  # 把 WAL 内容写回主文件，备份才完整
            conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        migrate.backup()
        with engine.begin() as conn:
            migrate.rename_legacy(conn)

    Base.metadata.create_all(engine)

    with engine.begin() as conn:
        if "legacy_gaps" in _tables(conn):
            migrate.copy_legacy(conn)
        if "review_events" in _tables(conn):
            migrate.move_review_events(conn)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
