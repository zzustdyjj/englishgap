"""Small self-service account store. Learning data lives in separately scoped stores."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import config, tenant

COOKIE = "saturn_session"
SESSION_SECONDS = 365 * 86400
_passwords = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
router = APIRouter()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextmanager
def database():
    db = sqlite3.connect(config.STORAGE_ROOT / "accounts.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize():
    config.STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    with database() as db:
        db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                password_hash TEXT, recovery_hash TEXT, activation_hash TEXT,
                created_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                expires_at REAL NOT NULL, renewed_at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS session_user ON sessions(user_id);
            CREATE TABLE IF NOT EXISTS rate_limits (
                key TEXT PRIMARY KEY, started_at REAL NOT NULL, attempts INTEGER NOT NULL);
        ''')
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM users WHERE id='owner'").fetchone():
            token = secrets.token_urlsafe(32)
            path = config.STORAGE_ROOT / "first001-activation.txt"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as file:
                file.write(token)
            db.execute("INSERT INTO users VALUES ('owner','first001',NULL,NULL,?,?)", (digest(token), time.time()))


def account_ids():
    with database() as db:
        return [row[0] for row in db.execute("SELECT id FROM users")]


def current(token):
    if not token or len(token) > 200:
        return None
    now = time.time()
    with database() as db:
        row = db.execute('''SELECT u.id,u.username,s.renewed_at FROM sessions s
            JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?
            AND u.password_hash IS NOT NULL''', (digest(token), now)).fetchone()
        if row and now - row['renewed_at'] > 86400:
            db.execute("UPDATE sessions SET renewed_at=?,expires_at=? WHERE token_hash=?", (now, now + SESSION_SECONDS, digest(token)))
        return dict(row) if row else None


def _session(db, user_id):
    token = secrets.token_urlsafe(32)
    now = time.time()
    db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
    db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (digest(token), user_id, now + SESSION_SECONDS, now))
    return token


def _reply(request, payload, token=None, clear=False):
    response = JSONResponse(payload, headers={"Cache-Control": "no-store"})
    if token:
        response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True,
                            secure=request.url.scheme == "https", samesite="lax", path="/")
    if clear:
        response.delete_cookie(COOKIE)
    return response


def _limit(request, action):
    # Persisted across workers/restarts; no account-existence hints in login/recovery errors.
    address = request.client.host if request.client else "unknown"
    key = digest(address + ':' + action)
    now = time.time()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM rate_limits WHERE started_at<?", (now - 600,))
        row = db.execute("SELECT attempts FROM rate_limits WHERE key=?", (key,)).fetchone()
        if row and row[0] >= (20 if action == 'register' else 30):
            raise HTTPException(429, "操作过于频繁，请稍后再试")
        db.execute('''INSERT INTO rate_limits VALUES (?,?,1)
            ON CONFLICT(key) DO UPDATE SET attempts=attempts+1''', (key, now))


class Credentials(BaseModel):
    username: str = Field(default="", max_length=64)
    password: str = Field(default="", max_length=128)
    confirm: str = Field(default="", max_length=128)
    recovery_code: str = Field(default="", max_length=200)
    activation: str = Field(default="", max_length=200)


def _username(raw):
    name = raw.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{3,32}", name):
        raise HTTPException(400, "账号需要 3–32 位字母、数字或下划线，不区分大小写")
    return name


def _password(body):
    if len(body.password) < 8:
        raise HTTPException(400, "密码至少需要 8 位")
    if body.password != body.confirm:
        raise HTTPException(400, "两次输入的密码不一致")
    return _passwords.hash(body.password)


def _recovery():
    code = secrets.token_hex(20).upper()
    return '-'.join(code[i:i+5] for i in range(0, len(code), 5))


def _recovery_hash(code):
    return digest(re.sub(r"[\s-]", "", code).upper())


@router.post('/api/account/register')
def register(body: Credentials, request: Request):
    _limit(request, 'register')
    name = _username(body.username)
    password_hash = _password(body)
    code, identity = _recovery(), uuid.uuid4().hex
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users WHERE username=?", (name,)).fetchone():
            raise HTTPException(409, "这个账号已被使用，请换一个")
        from .db import init_db
        with tenant.scope(identity):
            init_db()
        db.execute("INSERT INTO users VALUES (?,?,?,?,NULL,?)", (identity, name, password_hash, _recovery_hash(code), time.time()))
        token = _session(db, identity)
    return _reply(request, {'username': name, 'recovery_code': code}, token)


@router.post('/api/account/login')
def login(body: Credentials, request: Request):
    _limit(request, 'login')
    name = body.username.strip().lower()
    with database() as db:
        row = db.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
    try:
        if not row or not row['password_hash']:
            # Same expensive verification for nonexistent/unactivated accounts.
            _passwords.hash(body.password)
            raise HTTPException(400, "账号或密码不正确")
        _passwords.verify(row['password_hash'], body.password)
    except VerificationError:
        raise HTTPException(400, "账号或密码不正确") from None
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        latest = db.execute("SELECT password_hash FROM users WHERE id=?", (row['id'],)).fetchone()
        if latest[0] != row['password_hash']:
            raise HTTPException(400, "密码已更新，请重新登录")
        token = _session(db, row['id'])
    return _reply(request, {'username': name}, token)


@router.post('/api/account/recover')
def recover(body: Credentials, request: Request):
    _limit(request, 'recover')
    password_hash, code = _password(body), _recovery()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM users WHERE username=?", (body.username.strip().lower(),)).fetchone()
        if not row or not row['recovery_hash'] or not hmac.compare_digest(row['recovery_hash'], _recovery_hash(body.recovery_code)):
            raise HTTPException(400, "账号或恢复码不正确")
        db.execute("UPDATE users SET password_hash=?,recovery_hash=? WHERE id=?", (password_hash, _recovery_hash(code), row['id']))
        db.execute("DELETE FROM sessions WHERE user_id=?", (row['id'],))
    return _reply(request, {'username': row['username'], 'recovery_code': code}, clear=True)


@router.post('/api/account/activate')
def activate(body: Credentials, request: Request):
    _limit(request, 'activate')
    password_hash, code = _password(body), _recovery()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM users WHERE id='owner'").fetchone()
        if not row or not row['activation_hash'] or not hmac.compare_digest(row['activation_hash'], digest(body.activation)):
            raise HTTPException(400, "激活凭证无效或已经使用")
        db.execute("UPDATE users SET password_hash=?,recovery_hash=?,activation_hash=NULL WHERE id='owner'", (password_hash, _recovery_hash(code)))
        token = _session(db, 'owner')
    (config.STORAGE_ROOT / 'first001-activation.txt').unlink(missing_ok=True)
    return _reply(request, {'username':'first001', 'recovery_code':code}, token)


@router.post('/api/account/logout')
def logout(request: Request):
    with database() as db:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(request.cookies.get(COOKIE, '')),))
    return _reply(request, {'ok':True}, clear=True)


@router.get('/api/account/me')
def me(request: Request):
    return {'id':request.state.account['id'], 'username':request.state.account['username']}


class AccountMiddleware:
    """Pure ASGI keeps ownership alive for the entire streaming/file response."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not config.ACCOUNTS_ENABLED:
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        downstream_send = send

        async def safe_send(message):
            if message['type'] == 'http.response.start':
                message['headers'].extend([(b'x-frame-options', b'SAMEORIGIN'),
                    (b'x-content-type-options', b'nosniff'), (b'referrer-policy', b'no-referrer')])
                # Account mode bypasses the legacy middleware's cache headers.
                # Revalidate public assets too, including conditional 304 replies.
                if scope['path'].startswith('/static/'):
                    if not any(k.lower() == b'cache-control' and b'no-store' in v for k,v in message['headers']):
                        message['headers'] = [(k,v) for k,v in message['headers'] if k.lower() != b'cache-control']
                        message['headers'].append((b'cache-control', b'no-cache'))
            await downstream_send(message)

        send = safe_send
        path = request.url.path
        public = path.startswith(('/static/', '/android-get/')) or path in ('/login', '/api/account/login', '/api/account/register', '/api/account/recover', '/api/account/activate')
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('origin')
            valid_origin = not origin or origin == str(request.base_url).rstrip('/')
            if request.headers.get('x-saturn-request') != '1' or not valid_origin:
                return await JSONResponse({'detail':'请求来源无效，请刷新后重试'}, status_code=403)(scope, receive, send)
        if path == '/login' and request.method == 'GET':
            return await FileResponse(config.BASE_DIR/'static/accounts.html', headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer'})(scope, receive, send)
        if public:
            return await self.app(scope, receive, send)
        account = await run_in_threadpool(current, request.cookies.get(COOKIE))
        if not account:
            response = JSONResponse({'detail':'请先登录'}, status_code=401) if path.startswith(('/api/', '/uploads/')) else RedirectResponse('/login', status_code=303)
            return await response(scope, receive, send)
        expected = request.headers.get('x-saturn-account')
        if expected and not hmac.compare_digest(expected, account['id']):
            return await JSONResponse({'detail':'账户已切换，请刷新后重试', 'account_changed':True},
                status_code=409, headers={'X-Saturn-Account':account['id'],'Cache-Control':'no-store'})(scope, receive, send)
        scope.setdefault('state', {})['account'] = account

        async def private_send(message):
            if message['type'] == 'http.response.start':
                # Never reuse another account's media or API responses after switching accounts.
                message['headers'] = [(k,v) for k,v in message['headers'] if k.lower() != b'cache-control']
                message['headers'].append((b'cache-control',b'no-store'))
                message['headers'].append((b'x-saturn-account',account['id'].encode()))
                if path == '/':
                    renewal = _reply(request, {}, request.cookies[COOKIE])
                    message['headers'].extend((k,v) for k,v in renewal.raw_headers if k == b'set-cookie')
            await send(message)

        with tenant.scope(account['id']):
            await self.app(scope, receive, private_send)
