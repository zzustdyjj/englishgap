"""Read-only authenticated release routing; never trusts client channel claims."""
import hashlib
import os
import sqlite3
import time
import logging
from contextlib import closing
from http.cookies import SimpleCookie
from pathlib import Path

PORTS = {"stable": 8001, "first001": 8002, "mma": 8003}


def channel_for(username):
    return "first001" if username == "cheng" else username if username in ("first001", "mma") else "stable"


def identity(headers):
    cookie = SimpleCookie()
    try:
        cookie.load(dict(headers).get(b"cookie", b"").decode("latin1"))
        token = cookie["saturn_session"].value if "saturn_session" in cookie else ""
    except Exception:
        return None
    if not token or len(token) > 200:
        return None
    path = Path(os.environ["DATA_DIR"]) / "accounts.sqlite3"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)) as db:
        row = db.execute("""SELECT u.id,u.username FROM sessions s JOIN users u
            ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?
            AND u.password_hash IS NOT NULL""",
            (hashlib.sha256(token.encode()).hexdigest(), time.time())).fetchone()
    return row


async def app(scope, receive, send):
    try:
        user = identity(scope.get("headers", []))
        channel = channel_for(user[1] if user else None)
        status = 204
        headers = [(b"x-channel-upstream", f"127.0.0.1:{PORTS[channel]}".encode())]
    except sqlite3.Error as error:
        logging.getLogger(__name__).error('channel_auth_db_error type=%s code=%s',
            type(error).__name__, getattr(error, 'sqlite_errorname', 'unknown'))
        status, headers = 503, []
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": b""})
