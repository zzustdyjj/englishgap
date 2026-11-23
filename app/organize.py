"""每晚自动整理：一天过去（凌晨 4 点）后，后台把那天会话里还没整理的部分交给整理模型，
识别 GAP 入库、判定复习结果，再更新用户画像。白天只管学，不用手动结束。结果在“库状态”日历里看。

状态存在会话上（organize_status），服务重启也不丢；整理到一半重启的，标为失败，可以重试。
"""

import logging
import threading
import time
from datetime import date, datetime, timedelta

from sqlalchemy import select

from . import config, daily, extract, night_gap_job, record_all, tenant
from .db import SessionLocal
from .models import Conversation

log = logging.getLogger(__name__)
_after_hooks: list = []  # 整理完一段会话后要做的事（如更新画像）：hook(db, conv, results)


def after_organize(fn):
    _after_hooks.append(fn)
    return fn


def state(conv: Conversation) -> dict:
    return {
        "status": conv.organize_status or "",
        "error": conv.organize_error,
        "pending": extract.pending_count(conv),
        "organized_at": conv.organized_at.isoformat() if conv.organized_at else None,
    }


def start(conv_id: int, wait: bool = False) -> dict:
    """开始整理一段会话。没有新内容时什么也不做；正在整理时不重复开始。wait=True 时在当前线程里做完（测试用）。"""
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        if conv is None:
            return {"status": "", "error": None, "pending": 0, "organized_at": None}
        if conv.organize_status == "running" or not extract.pending_count(conv):
            return state(conv)
        conv.organize_status, conv.organize_error = "running", None
        db.commit()
        out = state(conv)
    if wait:
        _run(conv_id)
    else:
        tenant.Thread(target=_run, args=(conv_id,), daemon=True).start()
    return out


def _run(conv_id: int):
    error = None
    results: list[dict] = []
    try:
        results = record_all.record_one(conv_id)
    except record_all.Busy:
        error = "这段会话正在整理，稍后再试"
    except Exception as e:  # noqa: BLE001  失败了记下原因，日历上显示红色，可以重试
        error = str(e)[:300] or e.__class__.__name__
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        if conv is None:
            return
        if error is None:
            for hook in _after_hooks:
                try:
                    hook(db, conv, results)
                except Exception as e:  # noqa: BLE001  画像没更新不影响 GAP 入库
                    conv.organize_error = f"GAP 已入库，但更新画像失败：{e}"[:300]
        conv.organize_status = "failed" if error else ""
        if error:
            conv.organize_error = error
        conv.organized_at = datetime.now()
        db.commit()


def recover():
    """服务启动时：上次整理到一半就停了的，标为失败（可以重试）。"""
    with SessionLocal() as db:
        for conv in db.scalars(select(Conversation).where(Conversation.organize_status == "running")):
            conv.organize_status, conv.organize_error = "failed", "服务重启，整理中断了，可以重试"
        db.commit()


# ---------- 每晚自动整理 ----------

NIGHTLY_LOOKBACK_DAYS = 7  # 只补最近一周没整理的（更早的去日历上点）
CHECK_SECONDS = 600


def due(db, now: datetime | None = None) -> list[int]:
    """已经过去的日子里还有没整理内容的会话。今天的不算（白天还在学）；整理失败的不自动重试，免得反复失败反复花钱。"""
    today = daily.day_key(now)
    oldest = (date.fromisoformat(today) - timedelta(days=NIGHTLY_LOOKBACK_DAYS)).isoformat()
    ids = []
    for c in db.scalars(select(Conversation).order_by(Conversation.id)):
        if c.organize_status in ("running", "failed"):
            continue
        pending = extract._unrecorded(c)
        if not pending:
            continue
        # 按消息说的那天算：以前的会话今天又接着聊了，等今晚再整理
        day = max(daily.day_key(m.created_at) for m in pending)
        if oldest <= day < today and night_gap_job.covers(day) and not night_gap_job.admitted(db, day):
            continue  # Let the account's night agent write the new learning points first.
        if oldest <= day < today:
            ids.append(c.id)
    return ids


def nightly(now: datetime | None = None) -> list[int]:
    """把该整理的一段一段整理完（一段做完再下一段），返回整理了哪些会话。"""
    with SessionLocal() as db:
        ids = due(db, now)
    for conv_id in ids:
        start(conv_id, wait=True)
    return ids


def start_nightly():
    """后台每 10 分钟看一眼：过了凌晨 4 点，前一天的就整理掉；服务重启后也会补上。"""
    if not config.NIGHTLY_ORGANIZE:
        return
    night_gap_job.start()

    def loop():
        while True:
            try:
                if config.ACCOUNTS_ENABLED:
                    from .accounts import account_ids
                    for identity in account_ids():
                        try:
                            with tenant.scope(identity):
                                nightly()
                        except Exception:
                            log.exception("Account nightly organization failed")
                else:
                    nightly()
            except Exception:  # noqa: BLE001  这一轮出错下一轮再试
                log.exception("每晚整理出错")
            time.sleep(CHECK_SECONDS)

    tenant.Thread(target=loop, daemon=True, name="nightly-organize").start()
