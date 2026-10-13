"""会话结束后的异步整理：用户确认结束 → 后台把这段会话里还没整理的部分交给整理模型，
识别 GAP 入库、判定复习结果，再更新用户画像。不发通知；结果在“库状态”日历里看。

状态存在会话上（organize_status），服务重启也不丢；整理到一半重启的，标为失败，可以重试。
"""

import threading
from datetime import datetime

from sqlalchemy import select

from . import extract, record_all
from .db import SessionLocal
from .models import Conversation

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
        threading.Thread(target=_run, args=(conv_id,), daemon=True).start()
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
