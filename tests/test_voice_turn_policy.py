import asyncio
import json
import time
import pytest
from test_voice_resilience import bridge, dispatch
from app.realtime_voice import Turn


def test_explicit_thinking_keeps_input_but_never_speaks_a_timer_hint():
    async def scenario():
        b=bridge();t=Turn('one',0);b.current=t
        t.user={'id':1};t.transcript='等我想一下，先别告诉我';t.user_ready.set();t.stopped=time.monotonic()
        async def forbidden(turn):raise AssertionError('must not answer')
        b.reply=forbidden
        await b.respond(t)
        assert t.done and any(e['type']=='holding' for e in b.browser.events)
        assert not any(e['type']=='responding' for e in b.browser.events)
    asyncio.run(scenario())


def test_semantic_help_tool_is_delayed_and_cancelled_when_learner_continues():
    async def scenario():
        b=bridge();t=Turn('one',0);b.current=t
        t.user={'id':1};t.transcript='My electric bike...';t.user_ready.set();t.stopped=time.monotonic()
        t.tool_calls=[{'name':'give_turn_space','call_id':'c1','arguments':json.dumps({'kind':'searching','hint':'你想说电动车发生了什么？'})}]
        answered=[]
        async def reply(turn):answered.append(turn.raw_reply)
        b.reply=reply
        job=asyncio.create_task(b.respond(t));await asyncio.sleep(.06)
        assert any(e['type']=='continuation_wait' for e in b.browser.events)
        assert not answered
        t.cancelled=True
        await job
        assert not answered
    asyncio.run(scenario())


def test_delayed_hint_is_one_brief_reply_without_gap_markers():
    async def scenario():
        b=bridge();t=Turn('one',0);b.current=t
        t.user={'id':1};t.transcript='My electric bike...';t.user_ready.set();t.stopped=time.monotonic()-5
        t.tool_calls=[{'name':'give_turn_space','call_id':'c1','arguments':json.dumps({'kind':'searching','hint':'想说电动车发生了什么？'})}]
        spoken=[]
        async def reply(turn):spoken.append(turn.raw_reply)
        b.reply=reply
        await b.respond(t)
        assert spoken==['想说电动车发生了什么？']
        assert len([x for x in b.cloud.sent if x['type']=='conversation.item.create'])==1
    asyncio.run(scenario())


@pytest.mark.parametrize('text',['这个词怎么说？','I do not know how to say it.','Yes.','No.','嗯。','请不要等我，直接告诉我'])
def test_answers_and_help_requests_are_not_explicit_thinking(text):
    from app.voice_turn_policy import thinking_requested
    assert not thinking_requested(text)
