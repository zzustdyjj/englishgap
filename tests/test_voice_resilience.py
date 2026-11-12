import asyncio
import json
import time
from types import SimpleNamespace

from test_flow import client  # initialize isolated mock DB before app imports
from app.realtime_voice import Bridge, Turn


class Browser:
    def __init__(self): self.events = []; self.inputs = asyncio.Queue()
    async def send_json(self, event): self.events.append(event)
    async def receive(self): return await self.inputs.get()


class Cloud:
    def __init__(self): self.inputs = asyncio.Queue(); self.sent = []
    async def recv(self): return json.dumps(await self.inputs.get())
    async def send(self, event): self.sent.append(json.loads(event))


def bridge():
    b = Bridge(Browser(), SimpleNamespace(), 1, 'test', None)
    b.cloud = Cloud()
    return b


async def dispatch(b, events):
    task = asyncio.create_task(b.provider_events())
    for event in events: b.cloud.inputs.put_nowait(event)
    await asyncio.sleep(.03)
    if task.done(): task.result()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def test_failed_transcription_closes_only_that_turn_and_accepts_next_input():
    async def scenario():
        b = bridge()
        await dispatch(b, [
            {'type':'input_audio_buffer.speech_started', 'item_id':'one'},
            {'type':'input_audio_buffer.speech_stopped', 'item_id':'one'},
            {'type':'conversation.item.input_audio_transcription.failed', 'item_id':'one'},
            {'type':'input_audio_buffer.speech_started', 'item_id':'two'},
        ])
        assert any(e['type']=='turn_error' for e in b.browser.events)
        assert b.turns['one'].done and b.current.item == 'two' and not b.closed
    asyncio.run(scenario())


def test_duplicate_boundaries_and_done_do_not_duplicate_jobs_or_shift_responses():
    async def scenario():
        b = bridge(); b.audio_control = True
        started = []
        async def reply(turn): started.append(turn.id)
        b.reply = reply
        turn = Turn('one', 0); turn.user = {'id':1}; turn.transcript = 'Yes.'; turn.user_ready.set()
        b.current = turn; b.turns['one'] = turn
        await dispatch(b, [
            {'type':'input_audio_buffer.speech_stopped','item_id':'one'},
            {'type':'input_audio_buffer.speech_stopped','item_id':'one'},
            {'type':'response.created','response':{'id':'r1'}},
            {'type':'response.done','response':{'id':'r1','status':'completed'}},
            {'type':'response.done','response':{'id':'r1','status':'completed'}},
        ])
        assert len(started) == 1 and b.response_owner is None
        assert len([e for e in b.browser.events if e['type']=='speech_stop']) == 1
    asyncio.run(scenario())


def test_superseded_turn_settles_ui_but_still_accepts_late_transcription():
    async def scenario():
        b = bridge(); b.audio_control = True
        old = Turn('old', 0); b.turns['old'] = old; b.current = old
        await dispatch(b, [{'type':'input_audio_buffer.speech_started', 'item_id':'new'}])
        assert old.cancelled and old.done
        assert not old.input_started and not old.user_ready.is_set()
        assert any(e['type']=='cancelled' and e['turn']==old.id for e in b.browser.events)
    asyncio.run(scenario())


def test_paused_inflight_pcm_does_not_reach_provider():
    async def scenario():
        b = bridge(); b.paused = True
        task = asyncio.create_task(b.browser_events())
        await b.browser.inputs.put({'type':'websocket.receive','bytes':b'\0\x10'*1600})
        await asyncio.sleep(.01)
        await b.browser.inputs.put({'type':'websocket.disconnect'})
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True),1)
        assert not b.cloud.sent and b.received == 0
    asyncio.run(scenario())


def test_continuation_wait_releases_on_interrupt_without_running_old_reply():
    async def scenario():
        b = bridge(); turn = Turn('one', 0); b.current = turn
        turn.user = {'id':1}; turn.user_ready.set(); turn.transcript='I would like to.'
        turn.stopped = time.monotonic()
        task = asyncio.create_task(b.wait_to_reply(turn))
        await asyncio.sleep(.01)
        assert not task.done()
        turn.cancelled=True; turn.stop.set()
        assert await asyncio.wait_for(task, .2) is False
    asyncio.run(scenario())


def test_slow_context_refresh_never_blocks_microphone_frames():
    async def scenario():
        b = bridge(); b.api._listen_state = lambda *args: None
        import threading
        release = threading.Event()
        b.prepare = lambda: (release.wait(1), 'context')[1]
        task = asyncio.create_task(b.browser_events())
        try:
            await b.browser.inputs.put({'type':'websocket.receive','text':json.dumps({'type':'context'})})
            await b.browser.inputs.put({'type':'websocket.receive','bytes':b'\0\x10'*1600})
            await asyncio.sleep(.05)
            assert any(e['type']=='input_audio_buffer.append' for e in b.cloud.sent)
        finally:
            release.set();await b.browser.inputs.put({'type':'websocket.disconnect'})
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True),1)
            await asyncio.gather(*b.jobs, return_exceptions=True)
    asyncio.run(scenario())


def test_input_save_failure_does_not_leak_an_exception_into_call_watchdog():
    async def scenario():
        b=bridge();turn=Turn('one',0);b.current=turn
        async def fail(*args):raise OSError('disk failure')
        b.save_input=fail
        await b.receive_transcript(turn,'Hello')
        assert turn.done and turn.user_ready.is_set()
        assert b.browser.events[-1]['type']=='turn_error'
    asyncio.run(scenario())
