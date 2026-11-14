"""Synthetic authenticated accounts; imports existing HTTP/WS/cache rollout checks."""
from accounts_voice_rollout_check import clients, app, headers, TestClient

new=TestClient(app,headers=headers)
assert new.post('/api/account/register',json={'username':'brand_new','password':'test-password','confirm':'test-password'}).status_code==200
clients['brand_new']=new
for name,c in clients.items():
    cid=c.post('/api/conversations').json()['id']
    pair=c.post(f'/api/conversations/{cid}/messages',data={'text':f'original {name}'}).json()
    uid=pair['user']['id']
    allowed=name in {'first001','mma','sunny'}
    assert c.get(f'/api/messages/{uid}/rewrite').status_code==(200 if allowed else 404)
    r=c.post(f'/api/messages/{uid}/rewrite?username=first001',json={'text':'changed','expected_text':f'original {name}'})
    assert r.status_code==(200 if allowed else 404),r.text
    assert c.get(f'/api/conversations/{cid}').json()['messages'][0]['text']==('changed' if allowed else f'original {name}')
c=clients['first001'];c.post('/api/account/logout')
assert c.post('/api/account/login',json={'username':'control_user','password':'test-password'}).status_code==200
assert c.post('/api/messages/1/rewrite',json={'text':'changed','expected_text':'changed'}).status_code==404
print('PASS rewrite: 3 developers, ordinary/new accounts, same-browser switch, no URL opt-in')
