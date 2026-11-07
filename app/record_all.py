"""总的“记录”：一次整理所有还有未记录内容的对话（包括以前记录过、后来又接着聊的）。

仍然按对话逐段整理（判断追问、后来懂没懂都要看这段对话自己的上下文），几段同时进行。
任务状态按账户放在内存里。
"""

import threading
from concurrent.futures import as_completed
from .tenant import ThreadPoolExecutor
from datetime import datetime

from sqlalchemy import func, select

from . import extract, manage, tenant
from .db import SessionLocal
from .models import Conversation, Message

_pool = ThreadPoolExecutor(max_workers=3)
_lock = threading.RLock()
_busy: set[tuple[str, int]] = set()  # 账户 + 对话，避免同一段同时整理两次
_EMPTY_JOB: dict = {"running": False, "total": 0, "done": 0, "summary": {}, "failed": [], "started_at": None, "finished_at": None,
              "delete_after": False, "deleted": 0}


_jobs_by_account = {}

def _job():
    return _jobs_by_account.setdefault(tenant.owner(), dict(_EMPTY_JOB, summary={}, failed=[]))


class Busy(Exception):
    pass


def pending(db) -> list[dict]:
    """还有未记录消息的对话。"""
    rows = db.execute(select(Message.conversation_id, func.count())
                      .where(Message.record_batch_id.is_(None), Message.role != "material", Message.deleted_at.is_(None))
                      .group_by(Message.conversation_id)).all()
    out = []
    for conv_id, _ in rows:
        conv = db.get(Conversation, conv_id)
        if conv is not None and (n := extract.pending_count(conv)):
            out.append({"id": conv_id, "title": conv.title, "pending": n})
    return out


def status() -> dict:
    with _lock:
        return {**_job(), "summary": dict(_job()["summary"]), "failed": list(_job()["failed"])}


def record_one(conv_id: int) -> list[dict]:
    key = (tenant.owner(), conv_id)
    with _lock:
        if key in _busy:
            raise Busy()
        _busy.add(key)
    try:
        with SessionLocal() as db:
            conv = db.get(Conversation, conv_id)
            if conv is None:
                return []
            results: list[dict] = []
            try:
                while extract.pending_count(conv):  # 分段整理：每段做完就存，中途出错前面的不丢，重试从断的地方接着
                    try:
                        results += extract.record(db, conv, limit=extract.CHUNK_MESSAGES)
                    except extract.NothingToRecord:
                        break
                    db.expire(conv, ["messages"])
                return results
            except Exception:
                db.rollback()
                raise
    finally:
        with _lock:
            _busy.discard(key)


def _tally(summary: dict, results: list[dict]):
    for r in results:
        if r.get("review"):  # 对话里顺带复习到的旧 GAP
            key = "reviewed"
        elif r.get("merged") and not r["upgraded"]:
            key = "merged"
        elif r["status"] == "observing":
            key = "observing"
        elif r["is_new"]:
            key = "new"
        elif r["upgraded"]:
            key = "upgraded"
        else:
            key = "again"
        summary[key] = summary.get(key, 0) + 1


def start(only: list[int] | None = None, delete_after: bool = False) -> dict:
    """整理所有未记录的对话；only 指定时只整理这几段。delete_after：整理完把 only 里的对话删掉
    （整理失败的那段不删，免得内容丢失）。已经有任务在跑时：普通记录返回当前进度，要删除的抛 Busy。"""
    with SessionLocal() as db:
        ids = [p["id"] for p in pending(db) if only is None or p["id"] in only]
    with _lock:
        if _job()["running"]:
            if delete_after:
                raise Busy()
            return status()
        running = bool(ids) or delete_after
        _job().update(running=running, total=len(ids), done=0, failed=[], started_at=datetime.now().isoformat(),
                    summary={"new": 0, "observing": 0, "upgraded": 0, "again": 0, "merged": 0, "reviewed": 0},
                    finished_at=None if running else datetime.now().isoformat(), delete_after=delete_after, deleted=0)
    if running:
        tenant.Thread(target=_run, args=(ids, list(only or []) if delete_after else None), daemon=True).start()
    return status()


def _run(ids: list[int], delete: list[int] | None = None):
    futures = {_pool.submit(record_one, cid): cid for cid in ids}
    for f in as_completed(futures):
        cid = futures[f]
        try:
            results = f.result()
            with _lock:
                _tally(_job()["summary"], results)
        except Busy:
            pass
        except Exception as e:  # noqa: BLE001  一段失败不影响其他段，汇总里告诉用户
            with _lock:
                _job()["failed"].append({"id": cid, "error": str(e)[:200]})
        with _lock:
            _job()["done"] += 1
    if delete:
        with _lock:
            failed = {f["id"] for f in _job()["failed"]}
        try:
            with SessionLocal() as db:
                deleted = manage.delete_conversations(db, [i for i in delete if i not in failed])
        except Exception as e:  # noqa: BLE001
            deleted = 0
            with _lock:
                _job()["failed"].append({"id": None, "error": f"删除失败：{e}"[:200]})
        with _lock:
            _job()["deleted"] = deleted
    with _lock:
        _job()["running"] = False
        _job()["finished_at"] = datetime.now().isoformat()
