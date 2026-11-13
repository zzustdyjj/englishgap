from datetime import datetime,timedelta
import pytest
from sqlalchemy import select
from test_gap_recording import db,source,apply,item
from test_gap_scheduling import result
from app import main,extract,manage,trash
from app.models import Message,Gap,RecordBatch,ReviewAttempt
from app.gap_learning.models import GapEvidence


def test_http_prompt_and_completion_finalize_opportunity(db):
    from app.tutor.coaching import request_context
    from app.gap_learning.models import ReviewOpportunity
    from app.tutor.coaching_observer import schedule
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    g.due_at=datetime.now()-timedelta(days=1)
    for e in g.encounters:e.created_at=datetime.now()-timedelta(days=2)
    a2,u2=source(db,'I rode my bike to the laboratory this morning.',prior='How was your morning?',cid=u.conversation_id)
    history=main._chat_history(db.get(main.Conversation,u.conversation_id),tutor_context=request_context(u2))
    assert '纯拓展不自动加入复习' in history[0]['content']
    row=db.scalars(select(ReviewOpportunity).where(ReviewOpportunity.source_id==u2.id)).first()
    assert row
    reply=Message(conversation_id=u.conversation_id,role='assistant',text=f'[复习:{g.id}] Did you get there?')
    db.add(reply);db.commit()
    schedule(u2.id,reply.id)
    db.refresh(row);assert row.state=='emitted'


def test_frozen_voice_and_ordinary_prompts_unchanged(db,monkeypatch):
    from app.tutor.coaching import request_context
    a,u=source(db)
    monkeypatch.delenv('GAP_LEARNING_DEV')
    prompt=main._chat_history(db.get(main.Conversation,u.conversation_id),tutor_context=request_context(u))[0]['content']
    assert '纯拓展不自动加入复习' not in prompt


def test_dedicated_attempt_and_dispute_replay(db):
    from app.gap_learning import scheduling
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    attempt=ReviewAttempt(gap_id=g.id,mode='text',answer_text='The battery died.',verdict='pass',ai_verdict='pass')
    main._finish_attempt(db,g,attempt)
    assert g.review_count==1
    s=g.stability
    attempt.verdict='fail';scheduling.apply_attempt(db,g,attempt)
    assert g.review_count==1 and g.lapses==1 and g.stability<s


def test_audio_not_heard_is_unassessed(db):
    from app.gap_learning import scheduling
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id']);g.category='听力'
    a2,u2=source(db,'The battery stopped working.',prior='What did you hear?',cid=u.conversation_id)
    ev=result(db,g,u2,a2,day=2);ev.evidence.heard_without_text=False
    before=g.stability;scheduling.apply_result(db,g,ev)
    assert g.stability==before


def test_unfinished_utterance_never_becomes_gap(db):
    a,u=source(db,'I was enjoying');u.kind='incomplete'
    assert apply(db,a,u)==[]


def test_archive_keeps_learning_and_trash_purge_removes_evidence(db):
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    gid=g.id
    row_ids=list(db.scalars(select(GapEvidence.id).where(GapEvidence.source_id==u.id)))
    manage.delete_conversations(db,[u.conversation_id])
    rows=[db.get(GapEvidence,rid) for rid in row_ids]
    assert rows and all(r.archived for r in rows)
    a2,u2=source(db);g2=db.get(Gap,apply(db,a2,u2,key='different#含义')[0]['gap_id'])
    trash.move(db,u2.id)
    u2.deleted_at=datetime.now()-timedelta(days=8);db.commit()
    trash.purge_expired(db)
    assert not db.scalars(select(GapEvidence).where(GapEvidence.source_id==u2.id)).first()


def test_record_batch_cannot_reuse_old_source(db,monkeypatch):
    a,u=source(db);apply(db,a,u)
    old=u.id
    a2,u2=source(db,'还有别的表达吗？',cid=u.conversation_id)
    batch=RecordBatch(conversation_id=u.conversation_id);db.add(batch);db.flush()
    u.record_batch_id=batch.id;db.flush()
    monkeypatch.setattr(extract.llm,'complete',lambda *args,**kw:__import__('json').dumps({'items':[item(a,u,key='other#含义')]}))
    # The model must not create a new event based on already organized input.
    before=db.query(GapEvidence).count()
    extract.record(db,db.get(main.Conversation,u.conversation_id))
    assert db.query(GapEvidence).count()==before


def test_misheard_button_observes_without_pretending_failed_test(db):
    a,u=source(db)
    a.misheard=True
    results=extract.record_misheard(db,db.get(main.Conversation,a.conversation_id),a)
    assert len(results)==1
    g=db.get(Gap,results[0]['gap_id'])
    assert g.category=='听力' and g.status=='observing' and g.lapses==0
    count=db.query(GapEvidence).count()
    extract.record_misheard(db,db.get(main.Conversation,a.conversation_id),a)
    assert db.query(GapEvidence).count()==count


def test_specific_practice_does_not_inject_unrelated_due_queue(db):
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    g.due_at=datetime.now()-timedelta(days=1)
    a2,u2=source(db,'这个 freezing 带我练一下',prior='You could say I am freezing.',cid=u.conversation_id)
    assert main._drill_block(db,db.get(main.Conversation,u.conversation_id))==''


def test_missing_learning_fields_retries_instead_of_silently_losing_gap(db,monkeypatch):
    import json
    a,u=source(db)
    valid=item(a,u)
    incomplete={k:v for k,v in valid.items() if k!='learning'}
    calls=[]
    def respond(*args,**kw):
        calls.append(1)
        return json.dumps({'items':[incomplete if len(calls)==1 else valid]})
    monkeypatch.setattr(extract.llm,'complete',respond)
    out=extract.record(db,db.get(main.Conversation,u.conversation_id))
    assert len(calls)==2 and len(out)==1


@pytest.mark.parametrize('format_id',[str,lambda n:f'[{n}]',lambda n:f' [ {n} ] '])
def test_model_message_id_format_is_normalized_before_source_filter(db,monkeypatch,format_id):
    import json
    a,u=source(db)
    payload=item(a,u)
    payload['learning']['source_id']=format_id(u.id)
    payload['learning']['context_ids']=[format_id(a.id)]
    calls=[]
    def respond(*args,**kwargs):
        calls.append(1)
        return json.dumps({'items':[payload]})
    monkeypatch.setattr(extract.llm,'complete',respond)
    result=extract.record(db,db.get(main.Conversation,u.conversation_id))
    assert len(result)==1 and len(calls)==1
    evidence=db.scalars(select(GapEvidence).where(GapEvidence.source_id==u.id)).one()
    assert str(a.id) in evidence.source_hashes


@pytest.mark.parametrize('bad_id',[True,2.0,0,-1,'[1,2]','message 2','[2] or [3]','2.5',None,9223372036854775808])
def test_ambiguous_or_invalid_message_id_is_rejected(db,bad_id):
    from app.gap_learning.prompts import validate_payload
    a,u=source(db)
    for field,value in [('source_id',bad_id),('context_ids',[bad_id])]:
        payload=item(a,u)
        payload['learning'][field]=value
        with pytest.raises(main.llm.LLMError):
            validate_payload({'items':[payload]})


def test_normalized_ids_still_require_real_matching_sources(db):
    from app.gap_learning.prompts import validate_payload
    from app.gap_learning.evidence import validate_evidence
    a,u=source(db)
    other,_=source(db)
    payload=item(a,u)
    for changes in [{'source_id':'[999999]'}, {'context_ids':[f'[{other.id}]']},
                    {'quote':'This text was never said.'}]:
        candidate={**payload,'learning':{**payload['learning'],**changes}}
        validate_payload({'items':[candidate]})
        assert validate_evidence(db,candidate['learning']) is None


@pytest.mark.parametrize('partial',[True,False])
def test_interrupted_live_output_settles_review_budget(db,monkeypatch,partial):
    import asyncio
    from test_voice_resilience import Browser
    from app.realtime_voice import Bridge,Turn
    from app.gap_learning.models import ReviewOpportunity
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    row=ReviewOpportunity(id='interrupted',gap_id=g.id,source_id=u.id,
        conversation_id=u.conversation_id,mode='redirect',question='What happened?',
        created_at=datetime.now(),turn_index=1)
    db.add(row);db.commit()
    monkeypatch.setattr(main,'_spoken_reply',lambda *a,**kw:False)
    monkeypatch.setattr(main,'_schedule_title',lambda *a:None)
    async def scenario():
        b=Bridge(Browser(),main,u.conversation_id,'test',None)
        t=Turn('input',0);t.user={'id':u.id};t.user_ready.set()
        t.cancelled=True;t.stop.set()
        t.raw_reply=f'[复习:{g.id}] What happened to your battery?' if partial else ''
        await b.reply(t)
    asyncio.run(scenario())
    db.refresh(row)
    assert row.state==('emitted' if partial else 'cancelled')


@pytest.mark.parametrize('partial',[True,False])
def test_failed_http_stream_settles_review_budget(db,monkeypatch,partial):
    from test_flow import client
    from app.gap_learning.models import ReviewOpportunity
    from app.db import SessionLocal
    a,u=source(db);g=db.get(Gap,apply(db,a,u)[0]['gap_id'])
    gid=g.id;cid=u.conversation_id;db.commit()
    def history(conv,*args,**kwargs):
        with SessionLocal() as s:
            user=s.scalars(select(Message).where(Message.conversation_id==cid,
                Message.role=='user').order_by(Message.id.desc())).first()
            s.add(ReviewOpportunity(id='http-interrupted',gap_id=gid,source_id=user.id,
                conversation_id=cid,mode='redirect',question='What happened?',
                created_at=datetime.now(),turn_index=1));s.commit()
        return []
    def stream(*args,**kwargs):
        if partial:yield f'[复习:{gid}] What happened to your battery?'
        raise main.llm.LLMError('synthetic interrupted output')
    monkeypatch.setattr(main,'_chat_history',history)
    monkeypatch.setattr(main.llm,'stream',stream)
    monkeypatch.setattr(main,'_schedule_title',lambda *a:None)
    response=client.post(f'/api/conversations/{cid}/messages/stream',data={'text':'I went to work.','check':'false'})
    assert response.status_code==200
    db.expire_all()
    row=db.get(ReviewOpportunity,'http-interrupted')
    assert row.state==('emitted' if partial else 'cancelled')
