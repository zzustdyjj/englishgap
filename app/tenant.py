"""Explicit account context for requests, streaming responses and background workers."""
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from concurrent.futures import ThreadPoolExecutor as BaseExecutor
from threading import Thread as BaseThread
import re

_owner = ContextVar("learning_account", default=None)


def owner():
    from . import config
    value = _owner.get()
    if config.ACCOUNTS_ENABLED and value is None:
        raise RuntimeError("Learning storage requires an authenticated account context")
    return value or "legacy"


@contextmanager
def scope(account_id):
    if account_id != "owner" and not re.fullmatch(r"[a-f0-9]{32}", account_id):
        raise ValueError("Invalid internal account id")
    token = _owner.set(account_id)
    try:
        yield
    finally:
        _owner.reset(token)


def data_dir():
    from . import config
    identity = owner()
    return config.STORAGE_ROOT if identity in ("owner", "legacy") else config.STORAGE_ROOT / "users" / identity


class ThreadPoolExecutor(BaseExecutor):
    def submit(self, fn, /, *args, **kwargs):
        context = copy_context()
        return super().submit(context.run, fn, *args, **kwargs)


class Thread(BaseThread):
    def __init__(self, *, target, args=(), kwargs=None, **options):
        context = copy_context()
        super().__init__(target=lambda: context.run(target, *args, **(kwargs or {})), **options)
