"""Isolated account HTTP/WS routing check; never connects to a model or real DB."""
import os
import hashlib
import json
import tempfile
from pathlib import Path

os.environ.update(DATA_DIR=tempfile.mkdtemp(prefix='saturn_voice_rollout_'),
    ACCOUNTS_ENABLED='1', LLM_MODEL='mock', VOICE_MODEL='mock', TTS_PROVIDER='browser',
    ACCESS_PASSWORD='', LLM_EXTRA_BODY='', NIGHTLY_ORGANIZE='off')
os.environ.update(VOICE_INTENT_MODE='off',VOICE_INTENT_PROVIDER='typesafe')

from fastapi.testclient import TestClient
from app.main import app
from app import config, accounts, realtime_voice, realtime_voice_baseline

manifest = json.loads((config.BASE_DIR/'static/voice-baseline/manifest.json').read_text())
for filename, metadata in manifest['files'].items():
    content = (config.BASE_DIR/filename).read_bytes().replace(b'\r\n', b'\n')
    assert hashlib.sha256(content).hexdigest() == metadata['sha256_lf'], filename

config.REALTIME_MODEL = 'mock'
config.REALTIME_API_URL = 'mock'


async def report_bridge(self):
    await self.browser.accept()
    await self.browser.send_json({'implementation': type(self).__module__})
    await self.browser.close()


realtime_voice.Bridge.run = report_bridge
realtime_voice_baseline.Bridge.run = report_bridge
headers = {'X-Saturn-Request': '1'}
clients = {}
for name in ('first001', 'mma', 'sunny', 'control_user'):
    c = TestClient(app, headers=headers)
    if name == 'first001':
        r = c.post('/api/account/activate', json={'password':'test-password',
            'confirm':'test-password', 'activation':(config.STORAGE_ROOT/'first001-activation.txt').read_text()})
    else:
        r = c.post('/api/account/register', json={'username':name,
            'password':'test-password', 'confirm':'test-password'})
    assert r.status_code == 200, r.text
    clients[name] = c

builds = {}
for name, c in clients.items():
    new = name in {'first001', 'mma', 'sunny'}
    variant = 'voice-stability' if new else 'backup'
    assert c.get('/api/status').json()['voice_release'] == variant
    builds[name] = c.get('/api/version').json()['build']
    for filename in ('app.js', 'live-voice.js', 'listening.js'):
        path = config.BASE_DIR/'static'
        if not new: path /= 'voice-baseline'
        r = c.get('/static/'+filename, headers={'If-None-Match':'*'})
        assert r.status_code == 200
        assert r.content == (path/filename).read_bytes(), (name, filename)
        assert r.headers['cache-control'] == 'no-store'
        assert 'cookie' in r.headers.get('vary', '').lower()
    identity = c.get('/api/account/me').json()['id']
    with c.websocket_connect('/api/conversations/1/voice/live?account='+identity,
            headers={'Origin':'http://testserver'}) as ws:
        assert ws.receive_json()['implementation'] == ('app.realtime_voice' if new else 'app.realtime_voice_baseline')

assert builds['first001'] == builds['mma'] == builds['sunny']
assert builds['control_user'] != builds['first001']

# A cached URL must switch bytes when the same browser switches account.
c = clients['first001']
assert c.post('/api/account/logout').status_code == 200
assert c.post('/api/account/login', json={'username':'control_user','password':'test-password'}).status_code == 200
assert c.get('/static/app.js').content == (config.BASE_DIR/'static/voice-baseline/app.js').read_bytes()
assert c.get('/api/version').json()['build'] == builds['control_user']

# Neither a query string nor an untrusted identity header opts a user in.
r = c.get('/static/live-voice.js?username=sunny', headers={'X-Saturn-Account':'owner'})
assert r.content == (config.BASE_DIR/'static/voice-baseline/live-voice.js').read_bytes()
anon = TestClient(app)
assert anon.get('/static/app.js').content == (config.BASE_DIR/'static/voice-baseline/app.js').read_bytes()
assert anon.get('/api/status').status_code == 401
print('PASS: 3 allowed accounts use new HTTP+WS; other/new accounts use backup; account switching and cache isolation')

from app.realtime_voice_intent import IntentBridge
IntentBridge.run=report_bridge
os.environ.update(VOICE_INTENT_MODE='on',TYPESAFE_API_KEY='offline-fixture')
for name,c in clients.items():
    if name=='first001':
        c.post('/api/account/logout')
        assert c.post('/api/account/login',json={'username':name,'password':'test-password'}).status_code==200
    identity=c.get('/api/account/me').json()['id']
    with c.websocket_connect('/api/conversations/1/voice/live?account='+identity+'&username=sunny',headers={'Origin':'http://testserver'}) as ws:
        expected='app.realtime_voice_intent' if name in {'first001','mma','sunny'} else 'app.realtime_voice_baseline'
        assert ws.receive_json()['implementation']==expected
print('PASS: intent on routes only authenticated developer accounts; off retains previous Bridge')
os.environ.update(VOICE_INTENT_PROVIDER='siliconflow',SILICONFLOW_API_KEY='offline-fixture')
os.environ.pop('TYPESAFE_API_KEY',None)
for name,c in clients.items():
    identity=c.get('/api/account/me').json()['id']
    with c.websocket_connect('/api/conversations/1/voice/live?account='+identity,headers={'Origin':'http://testserver'}) as ws:
        assert ws.receive_json()['implementation']==('app.realtime_voice_intent' if name in {'first001','mma','sunny'} else 'app.realtime_voice_baseline')
print('PASS: SiliconFlow selected only for three authenticated developer accounts')

os.environ.update(VOICE_INTENT_PROVIDER='inkstone',INKSTONE_API_KEY='offline-fixture')
os.environ.pop('SILICONFLOW_API_KEY',None)
for name,c in clients.items():
    identity=c.get('/api/account/me').json()['id']
    with c.websocket_connect('/api/conversations/1/voice/live?account='+identity,headers={'Origin':'http://testserver'}) as ws:
        assert ws.receive_json()['implementation']==('app.realtime_voice_intent' if name in {'first001','mma','sunny'} else 'app.realtime_voice_baseline')
print('PASS: InkStone selected only for three authenticated developer accounts')
