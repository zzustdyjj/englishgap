from test_flow import client, new_conv, ask
from app import llm
from app.db import SessionLocal
from app.models import Message, Conversation


def test_rewrite_replaces_pair_and_only_uses_prefix(monkeypatch):
    cid = new_conv()
    first = ask(cid, 'before context').json()
    pair = ask(cid, 'old question', image=True).json()
    later = ask(cid, 'future secret').json()
    uid, aid = pair['user']['id'], pair['assistant']['id']
    seen = []
    monkeypatch.setattr('app.correct.check', lambda *a: None)
    monkeypatch.setattr(llm, 'complete', lambda history, *a, **kw: seen.append(str(history)) or 'replacement answer')
    response = client.post(f'/api/messages/{uid}/rewrite', json={'text':'new question', 'expected_text':'old question'})
    assert response.status_code == 200, response.text
    messages = client.get(f'/api/conversations/{cid}').json()['messages']
    assert [m['id'] for m in messages] == [first['user']['id'], first['assistant']['id'], uid, aid, later['user']['id'], later['assistant']['id']]
    assert messages[2]['text'] == 'new question'
    assert messages[2]['image_urls'] == pair['user']['image_urls']
    assert messages[3]['text'] == 'replacement answer'
    assert 'before context' in seen[-1] and 'future secret' not in seen[-1] and 'old question' not in seen[-1]
    assert client.post(f'/api/messages/{uid}/rewrite', json={'text':'stale', 'expected_text':'old question'}).status_code == 409


def test_failed_rewrite_is_atomic(monkeypatch):
    cid = new_conv(); pair = ask(cid, 'keep original').json()
    def failed(*a, **kw): raise llm.LLMError('offline')
    monkeypatch.setattr(llm, 'complete', failed)
    r = client.post(f"/api/messages/{pair['user']['id']}/rewrite", json={'text':'replacement', 'expected_text':'keep original'})
    assert r.status_code == 502
    with SessionLocal() as db:
        assert db.get(Message, pair['user']['id']).text == 'keep original'
        assert db.get(Message, pair['assistant']['id']).text == pair['assistant']['text']


def test_rewrite_rejects_wrong_role_and_unanswered():
    cid=new_conv(); pair=ask(cid, 'completed').json()
    assert client.post(f"/api/messages/{pair['assistant']['id']}/rewrite", json={'text':'x','expected_text':pair['assistant']['text']}).status_code == 409
    with SessionLocal() as db:
        m=Message(conversation_id=cid,role='user',text='still generating');db.add(m);db.commit();mid=m.id
    assert client.post(f'/api/messages/{mid}/rewrite', json={'text':'x','expected_text':'still generating'}).status_code == 409


def test_rewrite_retracts_only_its_evidence_and_keeps_other_learning(monkeypatch, tmp_path):
    from app import config
    from app.db import init_db
    from app.models import Gap, Encounter
    from app.message_rewrite import rewrite, MessageRewrite
    from app.gap_learning.models import GapEvidence
    from app.gap_learning.evidence import valid_row
    from sqlalchemy import select
    from test_gap_recording import source, apply
    monkeypatch.setattr(config,'STORAGE_ROOT',tmp_path)
    monkeypatch.setenv('GAP_LEARNING_DEV','1')
    init_db()
    with SessionLocal() as db:
        a,u=source(db); old=apply(db,a,u)[0]['gap_id']
        answer=Message(conversation_id=u.conversation_id,role='assistant',text='Old explanation')
        db.add(answer);db.flush()
        a2=a  # Independent later evidence, not a follow-up depending on the replaced answer.
        u2=Message(conversation_id=u.conversation_id,role='user',text='这里为什么还能用 die？')
        db.add(u2);db.flush()
        assert apply(db,a2,u2)[0]['gap_id']==old
        answer2=Message(conversation_id=u.conversation_id,role='assistant',text='Keep explanation')
        db.add(answer2);db.commit()
        rewrite(db,u.id,'换个问题',u.text)
        rows=list(db.scalars(select(GapEvidence).where(GapEvidence.gap_id==old)))
        assert db.get(Gap,old) is not None
        assert all(not valid_row(db,r) for r in rows if r.source_id==u.id)
        assert any(valid_row(db,r) for r in rows if r.source_id==u2.id)
        db.expire_all()
        assert all(e.question!= '这里 died 是什么意思？' for e in db.get(Gap,old).encounters)
        assert db.scalar(select(MessageRewrite)).snapshot['user']['text']=='这里 died 是什么意思？'
        rewrite(db,u2.id,'另一个问题',u2.text)
        assert db.get(Gap,old) is None


def test_rewrite_endpoint_is_gated(monkeypatch):
    monkeypatch.setattr('app.maintenance_rollout.enabled',lambda:False)
    assert client.get('/api/messages/1/rewrite').status_code==404
    assert client.post('/api/messages/1/rewrite',json={'text':'x','expected_text':'x'}).status_code==404


def test_deleted_boundaries_never_pair_with_a_later_answer():
    cid=new_conv();first=ask(cid,'first').json();later=ask(cid,'later').json()
    for mid in (first['assistant']['id'],later['user']['id']):
        assert client.post(f'/api/messages/{mid}/trash').status_code==200
    r=client.post(f"/api/messages/{first['user']['id']}/rewrite",json={'text':'replacement','expected_text':'first'})
    assert r.status_code==409
    with SessionLocal() as db:assert db.get(Message,later['assistant']['id']).text==later['assistant']['text']


def test_ambiguous_legacy_learning_is_preserved_before_generation(monkeypatch,tmp_path):
    from app import config
    from app.db import init_db
    from app.models import Encounter, Gap
    from app.message_rewrite import rewrite
    from test_gap_recording import source,apply
    from fastapi import HTTPException
    from sqlalchemy import select
    import pytest
    monkeypatch.setattr(config,'STORAGE_ROOT',tmp_path);monkeypatch.setenv('GAP_LEARNING_DEV','1');init_db()
    with SessionLocal() as db:
        a,u=source(db);gid=apply(db,a,u)[0]['gap_id']
        enc=db.scalar(select(Encounter));enc.source_records=None
        enc.clarified='old merged learning must remain'
        db.add(Message(conversation_id=u.conversation_id,role='assistant',text='reply'));db.commit()
        monkeypatch.setattr(llm,'complete',lambda *a,**kw:(_ for _ in ()).throw(AssertionError('must reject before model')))
        with pytest.raises(HTTPException) as error:rewrite(db,u.id,'new',u.text)
        assert error.value.status_code==409
        assert db.get(Gap,gid) and enc.clarified=='old merged learning must remain'


def test_independent_identical_review_survives_but_context_dependent_one_does_not(monkeypatch,tmp_path):
    from app import config
    from app.db import init_db
    from app.models import ReviewAttempt,Gap
    from app.message_rewrite import rewrite
    from test_gap_recording import source,apply
    monkeypatch.setattr(config,'STORAGE_ROOT',tmp_path);monkeypatch.setenv('GAP_LEARNING_DEV','1');init_db()
    with SessionLocal() as db:
        a,u=source(db);gid=apply(db,a,u)[0]['gap_id']
        answer=Message(conversation_id=u.conversation_id,role='assistant',text='shared words');db.add(answer);db.flush()
        later=Message(conversation_id=u.conversation_id,role='user',text='shared words');db.add(later);db.flush()
        apply(db,a,later)  # Independent context, despite identical words.
        independent=ReviewAttempt(gap_id=gid,mode='chat',answer_text='shared words',verdict='pass',
                                  source_message_id=later.id,conversation_id=u.conversation_id)
        db.add(independent)
        dependent=Message(conversation_id=u.conversation_id,role='user',text='different words');db.add(dependent);db.flush()
        apply(db,answer,dependent)
        bad=ReviewAttempt(gap_id=gid,mode='chat',answer_text='different words',verdict='pass',
                          source_message_id=dependent.id,conversation_id=u.conversation_id)
        db.add(bad);db.commit();goodid,badid=independent.id,bad.id
        rewrite(db,u.id,'new question',u.text)
        assert db.get(ReviewAttempt,goodid) is not None
        assert db.get(ReviewAttempt,badid) is None
        assert db.get(Message,dependent.id).text=='different words'
        assert db.get(Gap,gid) is not None


def test_late_voice_correction_cannot_overwrite_same_text_new_revision(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app.realtime_voice import Bridge
    from app import correct,main
    cid=new_conv();pair=ask(cid,'same text').json();uid=pair['user']['id'];events=[]
    def slow(*args):
        with SessionLocal() as db:
            m=db.get(Message,uid);m.revision+=1;m.correction={'edits':[]};db.commit()
        return {'edits':[{'original':'same','replacement':'stale'}]}
    monkeypatch.setattr(correct,'check',slow)
    async def send(*args,**kwargs):events.append(args)
    fake=SimpleNamespace(api=main,send=send)
    asyncio.run(Bridge.correction(fake,SimpleNamespace(user=pair['user'],transcript='same text'),''))
    assert not events
    with SessionLocal() as db:assert db.get(Message,uid).correction=={'edits':[]}
