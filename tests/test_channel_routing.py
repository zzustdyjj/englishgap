import asyncio
import hashlib
import importlib.util
import sqlite3
import time
import sys
import types
from contextlib import contextmanager
import pytest
from pathlib import Path

spec = importlib.util.spec_from_file_location('channel_router', Path(__file__).parents[1] / 'ops/channels/router.py')
router = importlib.util.module_from_spec(spec)
spec.loader.exec_module(router)


def test_authenticated_routing_and_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    db = sqlite3.connect(tmp_path / 'accounts.sqlite3')
    db.executescript('CREATE TABLE users(id,username,password_hash); CREATE TABLE sessions(token_hash,user_id,expires_at);')
    for name in ('first001', 'mma', 'sunny', 'ordinary', 'new-user', 'cheng'):
        db.execute('INSERT INTO users VALUES (?,?,?)', (name, name, 'hash'))
        db.execute('INSERT INTO sessions VALUES (?,?,?)', (hashlib.sha256(name.encode()).hexdigest(), name, time.time()+60))
    db.commit()
    for name in ('first001', 'mma', 'sunny', 'ordinary', 'new-user', 'cheng'):
        user = router.identity([(b'cookie', ('saturn_session='+name).encode()), (b'x-channel', b'mma')])
        assert router.channel_for(user[1]) == ('first001' if name=='cheng' else name if name in ('first001', 'mma') else 'stable')
    assert router.identity([(b'cookie', b'saturn_session=forged')]) is None
    db.execute('UPDATE sessions SET expires_at=0'); db.commit(); db.close()
    assert router.identity([(b'cookie', b'saturn_session=first001')]) is None
    (tmp_path / 'accounts.sqlite3').unlink()
    messages = []
    async def send(message): messages.append(message)
    asyncio.run(router.app({'headers': [(b'cookie', b'saturn_session=first001')]}, None, send))
    assert messages[0]['status'] == 503


@pytest.mark.parametrize('channel', ['stable', 'first001', 'mma'])
def test_runtime_scopes_startup_jobs_and_http_ws(channel, monkeypatch):
    monkeypatch.setenv('ENGLISHGAP_CHANNEL', channel)
    rows = [('1','first001'), ('2','mma'), ('3','sunny'), ('4','new-user'), ('5','cheng')]
    accounts = types.ModuleType('app.accounts')
    @contextmanager
    def database():
        yield types.SimpleNamespace(execute=lambda sql: rows)
    accounts.database = database
    package = types.ModuleType('app'); package.accounts = accounts
    async def business(scope, receive, send):
        await send({'type':'http.response.start','status':200,'headers':[]})
        await send({'type':'http.response.body','body':b'ok'})
    main = types.ModuleType('app.main'); main.app = business
    monkeypatch.setitem(sys.modules, 'app', package)
    monkeypatch.setitem(sys.modules, 'app.main', main)
    monkeypatch.setitem(sys.modules, 'router', router)
    spec = importlib.util.spec_from_file_location('isolated_runtime', Path(__file__).parents[1] / 'ops/channels/runtime.py')
    runtime = importlib.util.module_from_spec(spec); spec.loader.exec_module(runtime)
    assert accounts.account_ids() == [uid for uid,name in rows if router.channel_for(name)==channel]
    for name in ('first001','mma','sunny','cheng',None):
        monkeypatch.setattr(runtime,'identity',lambda headers: ('id',name) if name else None)
        for kind in ('http','websocket'):
            messages=[]
            async def send(message): messages.append(message)
            asyncio.run(runtime.app({'type':kind,'headers':[]},None,send))
            if router.channel_for(name)==channel:
                assert messages[0]['status']==200
                assert (b'x-englishgap-channel',channel.encode()) in messages[0]['headers']
            elif kind=='http': assert messages[0]['status']==403
            else: assert messages[0]=={'type':'websocket.close','code':1008}
