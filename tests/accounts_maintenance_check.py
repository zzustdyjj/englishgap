"""Real authenticated routing of recovered maintenance fixes, on synthetic data."""
from accounts_voice_rollout_check import clients, headers
from fastapi.testclient import TestClient
from app import main, config, tenant, maintenance_rollout, tts

clients['first001'].post('/api/account/login',json={'username':'first001','password':'test-password'})
new = TestClient(main.app, headers=headers)
assert new.post('/api/account/register',json={'username':'new_maintenance_user',
    'password':'test-password','confirm':'test-password'}).status_code == 200
clients['new_maintenance_user'] = new
tts.enabled = lambda: True
tts.stream_long = lambda _: iter(())

def check(c, expected):
    identity = c.get('/api/account/me').json()['id']
    with tenant.scope(identity):
        assert maintenance_rollout.enabled() == expected
        before = set(config.UPLOAD_DIR.iterdir())
    cid = c.post('/api/conversations').json()['id']
    result = c.post(f'/api/conversations/{cid}/messages/stream?username=first001', files=[
        ('images',('valid.png',b'png','image/png')),('images',('invalid.txt',b'bad','text/plain'))])
    assert result.status_code == 400
    with tenant.scope(identity):
        after = set(config.UPLOAD_DIR.iterdir())
        assert len(after - before) == (0 if expected else 1)
    result = c.post('/api/tts/stream',json={'text':'synthetic empty stream'})
    assert ('"type": "error"' in result.text) == expected
    assert ('"type": "done"' in result.text) != expected

for name, c in clients.items():
    check(c, name in {'first001','mma','sunny'})
c = clients['first001']
assert c.post('/api/account/logout').status_code == 200
assert c.post('/api/account/login',json={'username':'control_user','password':'test-password'}).status_code == 200
check(c, False)
print('PASS maintenance: three developers, ordinary/new users, spoofed query and same-browser account switch')
