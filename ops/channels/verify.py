"""Server-only checks. Temporary sessions are removed; no chat or GAP reads."""
import hashlib
import json
import secrets
import sqlite3
import ssl
import time
import urllib.request
import urllib.error
from pathlib import Path

BASE = Path('/opt/englishgap')
db = sqlite3.connect(BASE/'data/accounts.sqlite3')
rows = db.execute("SELECT id,username FROM users WHERE password_hash IS NOT NULL").fetchall()
tokens=[]
context=ssl._create_unverified_context()  # Existing deployment uses self-signed TLS.
try:
    tested=set()
    for uid,name in rows:
        channel=name if name in ('first001','mma') else 'stable'
        token=secrets.token_urlsafe(32); digest=hashlib.sha256(token.encode()).hexdigest()
        tokens.append(digest);now=time.time()
        db.execute('INSERT INTO sessions VALUES (?,?,?,?)',(digest,uid,now+120,now));db.commit()
        headers={'Cookie':'saturn_session='+token, 'X-Englishgap-Channel':'mma'}
        for filename in ('app.js','live-voice.js','listening.js'):
            req=urllib.request.Request('https://47.96.26.185:8000/static/'+filename+'?channel=mma',headers=headers)
            with urllib.request.urlopen(req,context=context,timeout=10) as r:
                assert r.headers['X-Englishgap-Channel']==channel
                assert r.headers['Cache-Control']=='no-store'
                source=BASE/'releases/20261114-inkstone/code/static'
                if name not in ('first001','mma','sunny'): source=source/'voice-baseline'
                assert r.read()==(source/filename).read_bytes()
        for other,port in [('stable',8001),('first001',8002),('mma',8003)]:
            if other==channel: continue
            try:
                urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{port}/api/version',headers=headers),timeout=5)
                raise AssertionError('Cross-channel access accepted')
            except urllib.error.HTTPError as e: assert e.code==403
        tested.add(channel)
        print('ROUTE_ASSETS_AND_BOUNDARY_OK', name if name in ('first001','mma','sunny') else 'ordinary-account',flush=True)
    assert tested=={'stable','first001','mma'}
    with urllib.request.urlopen('https://47.96.26.185:8000/login',context=context,timeout=10) as r:
        assert r.headers['X-Englishgap-Channel']=='stable'
    print('ANONYMOUS_STABLE_OK; DATA_NOT_EXPORTED',flush=True)
finally:
    db.executemany('DELETE FROM sessions WHERE token_hash=?',[(t,) for t in tokens]);db.commit();db.close()
    print('TEMP_SESSIONS_REMOVED',flush=True)
