"""访问密码登录（内部测试用，所有人共用一个密码、共用一份数据）。

- 每次登录发一个随机凭证放在 Cookie 里，服务器只存它的哈希：可以退出登录、退出所有设备。
- 凭证带着登录时密码的指纹：改了访问密码，以前的登录全部失效。
- 同一个 IP 连续输错 MAX_FAILS 次，锁定 LOCK_SECONDS 秒。
"""

import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta

from . import config
from .db import SessionLocal
from .models import AuthSession

COOKIE = "access"
SESSION_DAYS = 365  # 登录一次一直记住：一年内打开过就自动续期（见 valid）
MAX_FAILS = 5
LOCK_SECONDS = 15 * 60
FAIL_DELAY = 1.0  # 每次输错多等一会儿
CACHE_SECONDS = 60  # 验过的凭证在内存里记一分钟，不用每个请求都查库

_lock = threading.Lock()
_fails: dict[str, list[float]] = {}  # IP → 最近输错的时间
_valid: dict[str, float] = {}  # 凭证哈希 → 内存里有效到什么时候


def enabled() -> bool:
    return bool(config.ACCESS_PASSWORD)


def _pw_tag() -> str:
    return hmac.new(config.ACCESS_PASSWORD.encode(), b"english-gap-session", hashlib.sha256).hexdigest()[:32]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_password(password: str) -> bool:
    return hmac.compare_digest(password.encode(), (config.ACCESS_PASSWORD or "").encode())


# ---------- 限流 ----------

def _recent(ip: str, now: float) -> list[float]:
    times = [t for t in _fails.get(ip, []) if now - t < LOCK_SECONDS]
    _fails[ip] = times
    return times


def locked_for(ip: str) -> int:
    """这个 IP 还要锁多少秒（0 表示没锁）。"""
    now = time.time()
    with _lock:
        times = _recent(ip, now)
        return int(LOCK_SECONDS - (now - times[-MAX_FAILS])) + 1 if len(times) >= MAX_FAILS else 0


def note_failure(ip: str):
    with _lock:
        _recent(ip, time.time()).append(time.time())


def clear_failures(ip: str):
    with _lock:
        _fails.pop(ip, None)


# ---------- 登录凭证 ----------

def create_session(user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        db.add(AuthSession(token_hash=_hash(token), pw_tag=_pw_tag(), user_agent=user_agent[:300],
                           expires_at=datetime.now() + timedelta(days=SESSION_DAYS)))
        db.commit()
    return token


def valid(token: str | None) -> bool:
    if not token:
        return False
    h = _hash(token)
    now = time.time()
    with _lock:
        if _valid.get(h, 0) > now:
            return True
    with SessionLocal() as db:
        s = db.query(AuthSession).filter(AuthSession.token_hash == h).first()
        ok = s is not None and s.expires_at > datetime.now() and hmac.compare_digest(s.pw_tag, _pw_tag())
        if ok and s.expires_at - datetime.now() < timedelta(days=SESSION_DAYS - 1):  # 用着就续期（一天最多续一次）
            s.expires_at = datetime.now() + timedelta(days=SESSION_DAYS)
            db.commit()
    if ok:
        with _lock:
            _valid[h] = now + CACHE_SECONDS
    return ok


def revoke(token: str | None):
    if not token:
        return
    h = _hash(token)
    with SessionLocal() as db:
        db.query(AuthSession).filter(AuthSession.token_hash == h).delete()
        db.commit()
    with _lock:
        _valid.pop(h, None)


def revoke_all() -> int:
    """退出所有设备：所有登录凭证作废（包括自己的）。"""
    with SessionLocal() as db:
        n = db.query(AuthSession).delete()
        db.commit()
    with _lock:
        _valid.clear()
    return n


def client_ip(request) -> str:
    """真实的客户端 IP：经本机的 HTTPS 前置服务转发时取 X-Forwarded-For，否则取连接地址。"""
    host = request.client.host if request.client else ""
    forwarded = request.headers.get("x-forwarded-for")
    if host in ("127.0.0.1", "::1") and forwarded:
        return forwarded.split(",")[0].strip()
    return host
