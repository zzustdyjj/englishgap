"""Standalone real HTTP/SQLite multi-account check; run separately from legacy mock tests."""
import os
import tempfile
import subprocess
import sys
import json
from pathlib import Path

os.environ.update(DATA_DIR=tempfile.mkdtemp(prefix="saturn_accounts_"), ACCOUNTS_ENABLED="1",
                  LLM_MODEL="mock", VOICE_MODEL="mock", TTS_PROVIDER="browser",
                  ACCESS_PASSWORD="", LLM_EXTRA_BODY="", NIGHTLY_ORGANIZE="off")

# A real old single-user database and upload must survive enabling accounts.
subprocess.run([sys.executable, '-c', '''
from app.main import app
from app.db import SessionLocal
from app.models import Conversation, Message
from app import config
with SessionLocal() as db:
 c=Conversation(title="owner-original");db.add(c);db.flush()
 db.add(Message(conversation_id=c.id,role="user",text="keep this history"));db.commit()
(config.UPLOAD_DIR/'original.txt').write_text('owner-private')
'''], env={**os.environ, 'ACCOUNTS_ENABLED':'0'}, check=True)

from fastapi.testclient import TestClient
from app.main import app
from app import config, accounts, tenant, record_all, memory
from app.db import SessionLocal

headers = {"X-Saturn-Request": "1"}
a, b = TestClient(app, headers=headers), TestClient(app, headers=headers)
r = a.post('/api/account/register', json={'username':'alice','password':'testing-123', 'confirm':'testing-123'})
assert r.status_code == 200, (r.status_code, r.text)
recovery = r.json()['recovery_code']
assert b.post('/api/account/register', json={'username':'bob','password':'testing-456','confirm':'testing-456'}).status_code == 200
cid = a.post('/api/conversations', json={}).json()['id']
assert b.get(f'/api/conversations/{cid}').status_code == 404
assert len(b.get('/api/conversations').json()) == 0
print('PASS: accounts own separate conversation stores')

bad = {'username':'wrong','password':'testing-123','confirm':'different'}
assert a.post('/api/account/register', json=bad).status_code == 400
assert a.post('/api/account/register', json={**bad,'username':'ALICE','confirm':'testing-123'}).status_code == 409
assert a.post('/api/account/register', json={**bad,'username':'first001','confirm':'testing-123'}).status_code == 409
assert TestClient(app).post('/api/account/login', json=bad).status_code == 403
assert a.post('/api/account/login', json=bad, headers={'Origin':'https://evil.example'}).status_code == 403
assert TestClient(app).get('/uploads/original.txt').status_code == 401
assert a.get('/uploads/original.txt').status_code == 404

assert a.put('/api/memory/profile_user', json={'content':'Alice-only profile'}).status_code == 200
assert b.get('/api/memory').json()['profile_user'] == ''
PNG = bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082')
r = a.post(f'/api/conversations/{cid}/messages', data={'text':'normal 是什么意思？'}, files={'image':('a.png',PNG,'image/png')})
assert r.status_code == 200, r.text
conv = a.get(f'/api/conversations/{cid}').json()
image_url = conv['messages'][0]['image_url']
assert a.get(image_url).content == PNG
assert a.get(image_url).headers['cache-control'] == 'no-store'
assert b.get(image_url).status_code == 404
assert b.patch(f'/api/conversations/{cid}', json={'title':'stolen'}).status_code == 404
assert b.delete(f'/api/conversations/{cid}').status_code == 404
print('PASS: files, memory and mutations isolated; cross-origin writes rejected')

aid, bid = a.get('/api/account/me').json()['id'], b.get('/api/account/me').json()['id']
with tenant.ThreadPoolExecutor(max_workers=2) as pool:
 futures=[]
 for identity, expected in [(aid,'Alice-only profile'),(bid,'')]:
  with tenant.scope(identity):
   def read():
    with SessionLocal() as db: return tenant.owner(), memory.get(db,'profile_user')
   futures.append((identity, expected, pool.submit(read)))
 for identity, expected, future in futures:
  assert future.result() == (identity, expected)
with tenant.scope(aid):
 record_all._job()['done']=7
with tenant.scope(bid):
 assert record_all.status()['done']==0
try:
 SessionLocal()
 raise AssertionError('missing context was allowed')
except RuntimeError:
 pass

# Streaming background generation also writes only to the initiating account.
r=a.post(f'/api/conversations/{cid}/messages/stream', data={'text':'hello'})
assert r.status_code==200 and '"type": "done"' in r.text, r.text
assert b.get('/api/conversations').json()==[]
print('PASS: worker context, streaming, job state, fail-closed storage')

a2=TestClient(app,headers=headers)
assert a2.post('/api/account/login',json={'username':'alice','password':'testing-123'}).status_code==200
assert a.post('/api/account/logout').status_code==200
assert a.get('/api/account/me').status_code==401
assert a2.get('/api/account/me').status_code==200
reset=TestClient(app,headers=headers)
r=reset.post('/api/account/recover',json={'username':'alice','password':'new-password','confirm':'new-password','recovery_code':recovery})
assert r.status_code==200,r.text
assert r.json()['recovery_code']!=recovery
assert a2.get('/api/account/me').status_code==401
assert reset.post('/api/account/recover',json={'username':'alice','password':'new-password','confirm':'new-password','recovery_code':recovery}).status_code==400
assert a2.post('/api/account/login',json={'username':'alice','password':'testing-123'}).status_code==400
assert a2.post('/api/account/login',json={'username':'alice','password':'new-password'}).status_code==200
assert a2.get('/api/memory').json()['profile_user']=='Alice-only profile'
print('PASS: simultaneous sessions, current logout, recovery rotation and global revocation')

owner=TestClient(app,headers=headers)
activation=(config.STORAGE_ROOT/'first001-activation.txt').read_text()
body={'password':'owner-secret','confirm':'owner-secret','activation':activation}
assert owner.post('/api/account/activate',json=body).status_code==200
assert owner.post('/api/account/activate',json=body).status_code==400
assert not (config.STORAGE_ROOT/'first001-activation.txt').exists()
assert owner.get('/api/conversations/1').json()['messages'][0]['text']=='keep this history'
assert owner.get('/uploads/original.txt').text=='owner-private'
assert owner.get('/api/account/me').json()['username']=='first001'
with accounts.database() as db:
 assert db.execute("SELECT password_hash FROM users WHERE username='alice'").fetchone()[0].startswith('$argon2id$')
print('PASS: first001 activation is one-time; original history and upload preserved')

# A stale browser tab holds A's IDs but now sends B's shared cookie.
before = len(b.get('/api/conversations').json())
r = b.post('/api/conversations', json={}, headers={'X-Saturn-Account':aid})
assert r.status_code == 409, (r.status_code, 'stale account mutation must be rejected before dispatch')
assert len(b.get('/api/conversations').json()) == before
print('PASS: stale-tab account mismatch cannot mutate the newly signed-in account')
