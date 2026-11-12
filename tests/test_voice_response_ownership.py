import asyncio
import json
import time
from test_voice_resilience import bridge, dispatch
from app.realtime_voice import Turn


def ready(b, name):
    t=Turn(name,0);t.stopped=time.monotonic();t.user={'id':1}
    t.transcript='What does surprising mean?';t.user_ready.set()
    b.turns[name]=t;b.current=t
    return t


def test_discarded_input_never_owns_next_valid_answer():
    async def scenario():
        b=bridge()
        await dispatch(b,[{'type':'input_audio_buffer.speech_started','item_id':'empty'},
                          {'type':'input_audio_buffer.speech_stopped','item_id':'empty'}])
        await b.settle(b.current,'discard',abandon_input=True)
        valid=ready(b,'valid')
        await b.request_response()
        await dispatch(b,[{'type':'response.created','response':{'id':'reply-valid'}}])
        assert b.responses['reply-valid'] is valid
        assert len([e for e in b.cloud.sent if e['type']=='response.create'])==1
    asyncio.run(scenario())


def test_cancelled_request_keeps_ownership_until_done_then_latest_can_answer():
    async def scenario():
        b=bridge();old=ready(b,'old');await b.request_response()
        await b.settle(old)
        new=ready(b,'new');await b.request_response()
        assert len([e for e in b.cloud.sent if e['type']=='response.create'])==1
        await dispatch(b,[{'type':'response.created','response':{'id':'old-response'}},
                          {'type':'response.done','response':{'id':'old-response','status':'completed'}}])
        assert b.responses['old-response'] is old
        assert len([e for e in b.cloud.sent if e['type']=='response.create'])==2
        await dispatch(b,[{'type':'response.created','response':{'id':'new-response'}},
                          {'type':'response.text.delta','response_id':'old-response','delta':'stale'}])
        assert b.responses['new-response'] is new and not new.raw_reply
    asyncio.run(scenario())


def test_resume_command_rejects_incorrect_thinking_tool_and_requests_answer_once():
    async def scenario():
        b=bridge();t=ready(b,'continue');t.transcript='你继续。'
        t.tool_calls=[{'name':'give_turn_space','call_id':'bad-wait','arguments':json.dumps({'kind':'thinking'})}]
        assert await b.wait_to_reply(t) is False  # a bounded regeneration, not silent holding
        assert not any(e['type']=='holding' for e in b.browser.events)
        assert any(e['type']=='response.create' for e in b.cloud.sent)
        assert not t.cancelled
    asyncio.run(scenario())


def test_failed_or_empty_late_asr_finishes_cancelled_input_placeholder():
    async def scenario():
        b=bridge();t=Turn('cancelled',0);b.turns[t.item]=t;b.current=t
        await b.settle(t)
        await dispatch(b,[{'type':'conversation.item.input_audio_transcription.failed','item_id':t.item}])
        assert b.browser.events[-1]['input_pending'] is False
        other=Turn('empty',0);b.turns[other.item]=other;b.current=other
        await b.settle(other)
        await b.save_input(other,'')
        assert b.browser.events[-1]['type']=='discard'
        async def fail(*args):raise RuntimeError('storage failure')
        b.save_input=fail
        await b.receive_transcript(other,'Valid late input')
        assert b.browser.events[-1]['type']=='cancelled' and b.browser.events[-1]['input_pending'] is False
    asyncio.run(scenario())
