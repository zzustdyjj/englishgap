"""同一账户、同一会话的提炼和垃圾箱操作串行；当前服务为单进程。"""
from contextlib import contextmanager
from functools import wraps
from threading import Lock
from weakref import WeakValueDictionary

from fastapi import HTTPException
from . import tenant

_guard = Lock()
_locks = WeakValueDictionary()


@contextmanager
def editing(conv_id, *, wait=False):
    key = (tenant.owner(), conv_id)
    with _guard:
        lock = _locks.setdefault(key, Lock())
    if not lock.acquire(blocking=wait):
        raise HTTPException(409, '这段对话正在整理，完成后再操作')
    try:
        yield
    finally:
        lock.release()


def recording(fn):
    @wraps(fn)
    def run(db, conv, *args, **kwargs):
        with editing(conv.id, wait=True):
            db.expire(conv, ['messages'])
            return fn(db, conv, *args, **kwargs)
    return run
