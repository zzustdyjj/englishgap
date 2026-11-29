import asyncio
import time
from types import SimpleNamespace

from test_flow import client,new_conv
from test_voice_resilience import Browser,Cloud
from app import main
from app.db import SessionLocal
from app.models import Message
from app.tutor.jev_choice import ChoiceOutcome


class Judge:
    def __init__(self,action='wait'):self.action=action;self.calls=[];self.release=None
    async def judge(self,ctx,parts,hold,**kwargs):
        self.calls.append(list(parts))
        if self.release:await self.release.wait()
        return ChoiceOutcome(self.action,'ok',1)


def bridge(judge):
    from app.realtime_voice_intent import IntentBridge
    b=IntentBridge(Browser(),main,new_conv(),'legacy',None)
    b.cloud=Cloud();b.context='';b.judge=judge;b.instructions='Test'
    b.requests=[]
    async def request():b.requests.append(b.current)
    b.request_response=request
    return b


async def fragment(b,item,text):
    await b.handle_input_event({'type':'input_audio_buffer.speech_started','item_id':item,'audio_start_ms':0})
    await b.handle_input_event({'type':'input_audio_buffer.speech_stopped','item_id':item,'audio_end_ms':10})
    await b.handle_input_event({'type':'conversation.item.input_audio_transcription.completed','item_id':item,'transcript':text})
    # Wait for the state being asserted, not a machine-dependent 80 ms sleep.
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        if b.current.input_job and b.current.input_job.done():
            b.current.input_job.result()
            return
        if b.judge.release and b.current.intent.phase=='judging':return
        await asyncio.sleep(.01)
    raise AssertionError('Intent processing did not settle within 3 seconds')


async def cleanup(b):
    b.closed=True
    for t in b.jobs:t.cancel()
    await asyncio.gather(*b.jobs,return_exceptions=True)


def test_saved_waiting_input_has_id_and_deleted_turn_cannot_resume_or_reply():
    async def run():
        b=bridge(Judge('wait'))
        await fragment(b,'delete-a','I was going to')
        turn=b.current
        saved=[e for e in b.browser.events if e['type']=='input_saved']
        assert saved and saved[-1]['user']['id']==turn.user['id']
        # A client cannot cancel an undeleted source by claiming deletion.
        assert await b.handle_browser_control({'type':'message_deleted','message_id':turn.user['id']})
        assert not turn.cancelled
        from app import trash
        with SessionLocal() as db:trash.move(db,turn.user['id'])
        # A stale source must not cancel a provider response owned by another turn.
        turn.response_id='old-response'
        b.response_owner=SimpleNamespace(cancelled=False)
        sent_before=len(b.cloud.sent)
        assert await b.handle_browser_control({'type':'message_deleted','message_id':turn.user['id']})
        assert len(b.cloud.sent)==sent_before
        assert turn.cancelled and turn.done
        assert not b.commit_input(turn)
        await b.save_input(turn,'must not resurrect')
        with SessionLocal() as db:
            assert db.get(Message,turn.user['id']).deleted_at is not None
        await fragment(b,'delete-b','A new question')
        assert b.current.id!=turn.id
        assert b.current.utterance.text=='A new question'
        await cleanup(b)
    asyncio.run(run())


def test_wait_keeps_one_incomplete_draft_then_continuation_commits_one_message(monkeypatch):
    async def run():
        j=Judge();b=bridge(j)
        await fragment(b,'a','Many people were enjoying.')
        first=b.current;root=first.id
        with SessionLocal() as db:
            rows=db.query(Message).filter_by(conversation_id=b.conv_id).all()
            assert len(rows)==1 and rows[0].kind=='incomplete' and rows[0].correction is None
        assert not b.requests
        first.stopped=time.monotonic()-90
        j.action='reply'
        await fragment(b,'b','The fresh air.')
        assert b.current.id==root and b.current is not first and first.cancelled
        assert len(b.requests)==1
        assert j.calls[-1]==['Many people were enjoying.','The fresh air.']
        assert b.commit_input(b.current)
        with SessionLocal() as db:
            rows=db.query(Message).filter_by(conversation_id=b.conv_id).all()
            assert len(rows)==1 and rows[0].kind is None
            assert rows[0].text=='Many people were enjoying the fresh air.'
        await cleanup(b)
    asyncio.run(run())


def test_wait_keeps_waiting_while_judge_says_wait(monkeypatch):
    # 书生一直说等：代码不再强行追问，接着等、隔几秒再请书生看；复查有上限
    from app import realtime_voice_intent as module
    monkeypatch.setattr(module,'WAIT_RECHECK_SECONDS',.02)
    monkeypatch.setattr(module,'MAX_WAIT_RECHECKS',3)
    async def run():
        b=bridge(Judge('wait'))
        await fragment(b,'a','I was going to')
        turn=b.current
        for _ in range(10):
            await asyncio.sleep(.05)
        assert len(b.judge.calls)==4 and not b.requests
        assert not turn.input_incomplete and turn.intent.phase=='waiting'
        await cleanup(b)
    asyncio.run(run())


def test_wait_recheck_reply_does_not_mark_complete_request_incomplete(monkeypatch):
    from app import realtime_voice_intent as module
    monkeypatch.setattr(module,'WAIT_RECHECK_SECONDS',.08)
    async def run():
        j=Judge('wait');b=bridge(j)
        await fragment(b,'a','昨天只睡了很少的小时，用英语怎么表达？')
        j.action='reply';turn=b.current
        await turn.intent_recheck
        assert b.requests==[turn] and not turn.input_incomplete
        await cleanup(b)
    asyncio.run(run())


def test_resume_invalidates_old_recheck_and_explicit_wait_has_no_timer(monkeypatch):
    from app import realtime_voice_intent as module
    monkeypatch.setattr(module,'WAIT_RECHECK_SECONDS',.06)
    async def run():
        b=bridge(Judge('wait'))
        await fragment(b,'a','I was going to')
        old=b.current
        await b.handle_input_event({'type':'input_audio_buffer.speech_started','item_id':'b'})
        await old.intent_recheck
        assert not b.requests and len(b.judge.calls)==1
        await cleanup(b)
        # “让我想一下”不再靠关键词：和别的“等”一样，过几秒请书生再看
        b=bridge(Judge('wait'))
        await fragment(b,'a','先别说，让我想一下')
        assert getattr(b.current,'intent_recheck',None) and not b.current.intent.explicit_wait
        await cleanup(b)
    asyncio.run(run())


def test_new_speech_invalidates_inflight_reply_and_keeps_pcm_fragments():
    async def run():
        j=Judge('reply');j.release=asyncio.Event();b=bridge(j)
        b.frames.append((0,b'\x01\x02'*160));b.received=320
        await fragment(b,'a','I was going to')
        old=b.current
        await b.handle_input_event({'type':'input_audio_buffer.speech_started','item_id':'b','audio_start_ms':10})
        j.release.set();await asyncio.sleep(.05)
        assert not b.requests and old.cancelled and b.current.id==old.id
        b.frames.clear()
        assert b.audio(b.current)==b'\x01\x02'*160
        await cleanup(b)
    asyncio.run(run())


def test_stale_generation_cannot_commit_after_resume():
    async def run():
        b=bridge(Judge('reply'));await fragment(b,'a','It was nice.')
        old=b.current;assert b.requests==[old]
        await b.handle_input_event({'type':'input_audio_buffer.speech_started','item_id':'b'})
        assert not b.commit_input(old)
        with SessionLocal() as db:
            assert db.query(Message).filter_by(conversation_id=b.conv_id).one().kind=='incomplete'
        await cleanup(b)
    asyncio.run(run())


def test_hangup_flush_does_not_duplicate_draft():
    async def run():
        b=bridge(Judge());await fragment(b,'a','My thought is')
        await b.flush_pending_inputs();await b.flush_pending_inputs()
        with SessionLocal() as db:
            rows=db.query(Message).filter_by(conversation_id=b.conv_id).all()
            assert len(rows)==1 and rows[0].kind=='incomplete'
        await cleanup(b)
    asyncio.run(run())


def test_developer_draft_is_excluded_from_recording_memory_and_evidence(monkeypatch):
    from app import extract,memory
    from app.gap_learning import rollout
    from app.tutor.evidence import record_learning_event,LearningEvent
    import pytest
    monkeypatch.setattr(rollout,'enabled',lambda:True)
    cid=new_conv()
    with SessionLocal() as db:
        draft=Message(conversation_id=cid,role='user',text='I would like to',kind='incomplete')
        db.add(draft);db.commit()
        conv=main._get_conv(db,cid)
        assert extract._unrecorded(conv)==[] and memory.visible_messages(conv)==[]
        from app.gap_learning.opportunities import prompt_block
        from app.tutor.coaching import request_context
        assert '不主动制造复习' in prompt_block(db,conv,request_context(draft))
        with pytest.raises(ValueError):record_learning_event(db,LearningEvent('draft','fail',draft.id))
        draft.kind=None;db.commit()
        assert extract._unrecorded(conv)==[draft] and memory.visible_messages(conv)==[draft]


def test_unfinished_input_cannot_bypass_judge_and_generation_is_cancelled():
    async def run():
        from app.realtime_voice_intent import IntentBridge
        b=bridge(Judge());del b.request_response
        await fragment(b,'a','I was going to')
        await b.request_response()
        assert b.response_owner is None
        b.current.intent.phase='preparing'
        await b.request_response()
        old=b.current
        assert b.response_owner is old
        old.response_id='response-1'
        await b.handle_input_event({'type':'input_audio_buffer.speech_started','item_id':'b'})
        assert any(x.get('type')=='response.cancel' for x in b.cloud.sent)
        assert old.cancelled and not b.commit_input(old)
        await cleanup(b)
    asyncio.run(run())


def test_muting_pending_judgment_preserves_draft_without_waiting_forever():
    async def run():
        j=Judge('reply');j.release=asyncio.Event();b=bridge(j)
        await fragment(b,'a','My thought is')
        turn=b.current
        assert await b.handle_browser_control({'type':'pause'}) is False
        j.release.set();await asyncio.sleep(.03)
        assert turn.done and not b.requests
        with SessionLocal() as db:
            row=db.query(Message).filter_by(conversation_id=b.conv_id).one()
            assert row.kind=='incomplete' and row.text=='My thought is'
        await cleanup(b)
    asyncio.run(run())


def test_admission_ack_commits_only_current_revision():
    async def run():
        b=bridge(Judge('reply'));await fragment(b,'a','谢谢。')
        turn=b.current
        task=asyncio.create_task(b.wait_to_reply(turn));await asyncio.sleep(0)
        await b.handle_browser_control({'type':'intent_ack','turn':turn.id,'revision':{},'allowed':True})
        assert not task.done()
        await b.handle_browser_control({'type':'intent_ack','turn':turn.id,'revision':turn.intent_revision,'allowed':True})
        assert await task and turn.intent.committed
        await cleanup(b)
    asyncio.run(run())
