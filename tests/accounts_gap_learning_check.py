"""Temporary-account integration: developer cohorts, workers, switching, new users."""
from accounts_voice_rollout_check import clients, headers
from fastapi.testclient import TestClient
from app import tenant,main
from app.db import SessionLocal
from app.models import Message,RecordBatch,Gap
from app.gap_learning import rollout
from app import extract

assert clients['first001'].post('/api/account/login',json={'username':'first001','password':'test-password'}).status_code==200
for name,c in clients.items():
    identity=c.get('/api/account/me').json()['id']
    cid=c.post('/api/conversations').json()['id']
    expected=name in rollout.DEVELOPERS
    with tenant.scope(identity),SessionLocal() as db:
        assert rollout.enabled()==expected
        conv=main._get_conv(db,cid)
        user=Message(conversation_id=cid,role='user',text='懂了，还有其他更地道的说法吗？')
        reply=Message(conversation_id=cid,role='assistant',text='We can say the battery died.')
        db.add_all([reply,user]);db.flush()
        batch=RecordBatch(conversation_id=cid);db.add(batch);db.flush()
        data={'unit':{'type':'expression','key':'battery died','display':'battery died'},'gap_type':'不会用',
            'evidence':{'strength':'strong'},'learning':{'source_id':user.id,'context_ids':[reply.id],
              'quote':user.text,'target':'battery died','intent':'exploration','outcome':'explained'},
            'encounter':{'question':user.text}}
        results=extract.apply_items(db,conv,batch,[data],[],{},{})
        assert bool(results) is not expected,(name,results)  # legacy unchanged, dev rejects expansion
        db.commit()
        # ContextVar-preserving pool must carry exactly this account.
        with tenant.ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(rollout.enabled).result()==expected
    assert c.get('/api/gaps').status_code==200

c=clients['first001']
assert c.post('/api/account/logout').status_code==200
assert c.post('/api/account/login',json={'username':'control_user','password':'test-password'}).status_code==200
identity=c.get('/api/account/me').json()['id']
with tenant.scope(identity):assert not rollout.enabled()
new=TestClient(main.app,headers=headers)
assert new.post('/api/account/register',json={'username':'gap_new_user','password':'test-password','confirm':'test-password'}).status_code==200
identity=new.get('/api/account/me').json()['id']
with tenant.scope(identity):assert not rollout.enabled()
print('PASS GAP rollout: three developers, ordinary/new, background scope, browser switch, isolated storage')
