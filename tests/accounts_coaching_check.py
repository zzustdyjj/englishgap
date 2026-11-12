"""Own-account coaching gate and HTTP context check, temporary databases only."""
from accounts_voice_rollout_check import clients, headers
from fastapi.testclient import TestClient
from app import accounts, tenant, main
from app.db import SessionLocal
from app.tutor import coaching
from app.models import Message

# The imported check intentionally leaves first001's browser logged into control_user.
assert clients['first001'].post('/api/account/login',json={'username':'first001','password':'test-password'}).status_code==200
for name,c in clients.items():
    new=name in coaching.DEVELOPERS
    state=c.get('/api/tutor/coaching')
    assert state.status_code==(200 if new else 404),(name,state.text)
    identity=c.get('/api/account/me').json()['id']
    cid=c.post('/api/conversations').json()['id']
    with tenant.scope(identity),SessionLocal() as db:
        assert coaching.enabled()==new
        conv=main._get_conv(db,cid)
        prompt=main._chat_history(conv)[0]['content']
        assert ('按需讲解与渐进适配' in prompt)==new
        user=Message(conversation_id=cid,role='user',text='I cannot understand the word exhibition.')
        reply=Message(conversation_id=cid,role='assistant',text='An exhibition is a public display.')
        db.add_all([user,reply]);db.flush()
        saved=coaching.store(db,coaching.request_context(user),reply.id,{'evidence':[{'dimension':'vocabulary',
            'outcome':'difficulty','level':2,'target':'exhibition','quote':user.text,'basis':'explicit_difficulty'}]})
        assert saved==new
        db.commit()
    if new:
        assert c.get('/api/tutor/coaching').json()['observed_turns']==1
    else:
        assert c.get('/api/tutor/coaching?username=first001').status_code==404
c=clients['first001']
assert c.post('/api/account/logout').status_code==200
assert c.post('/api/account/login',json={'username':'control_user','password':'test-password'}).status_code==200
assert c.get('/api/tutor/coaching').status_code==404
new=TestClient(main.app,headers=headers)
assert new.post('/api/account/register',json={'username':'brand_new','password':'test-password','confirm':'test-password'}).status_code==200
assert new.get('/api/tutor/coaching').status_code==404
print('PASS coaching: three developers, ordinary/new accounts, own data and same-browser switching')
