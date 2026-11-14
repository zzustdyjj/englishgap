import asyncio
import base64
import time
import pytest
from test_flow import client, new_conv
from test_voice_resilience import Browser, Cloud
from app import main, realtime_voice
from app.realtime_voice import Bridge, Turn


def test_native_audio_waits_for_admission_streams_before_done_and_skips_tts(monkeypatch):
    monkeypatch.setenv('VOICE_NATIVE_AUDIO', 'on')
    monkeypatch.setenv('VOICE_TEACHING_TOOLS', 'off')
    monkeypatch.setattr(main, '_spoken_reply', lambda *a, **k: pytest.fail('Native response must not use TTS'))
    async def run():
        b = Bridge(Browser(), main, new_conv(), 'legacy', None)
        b.cloud = Cloud(); b.context = ''
        t = Turn('input', 0); t.stopped = time.monotonic()
        b.current = t; b.turns[t.item] = t; b.response_owner = t
        await b.save_input(t, 'Please say hello slowly.')
        gate = asyncio.Event()
        async def admit(turn):
            await gate.wait()
            return not turn.cancelled
        b.wait_to_reply = admit
        worker = asyncio.create_task(b.provider_events())
        def emit(e): b.cloud.inputs.put_nowait(e)
        emit({'type':'response.created','response':{'id':'native1'}})
        emit({'type':'response.audio_transcript.delta','response_id':'native1','delta':'Hello there.'})
        pcm = b'\x01\x00' * 2400
        emit({'type':'response.audio.delta','response_id':'native1','delta':base64.b64encode(pcm).decode()})
        await asyncio.sleep(.05)
        assert not any(e['type']=='pcm' for e in b.browser.events)
        gate.set()
        for _ in range(100):
            if any(e['type']=='pcm' for e in b.browser.events): break
            await asyncio.sleep(.01)
        assert any(e['type']=='pcm' for e in b.browser.events), 'Audio must stream before response.done'
        assert any(e['type']=='reply_delta' and e['text']=='Hello there.' for e in b.browser.events)
        emit({'type':'response.done','response':{'id':'native1','status':'completed'}})
        for _ in range(100):
            if any(e['type']=='done' for e in b.browser.events): break
            await asyncio.sleep(.01)
        done = next(e for e in b.browser.events if e['type']=='done')
        assert done['assistant']['text']=='Hello there.'
        assert done['assistant']['audio_url']
        count=sum(e['type']=='pcm' for e in b.browser.events)
        emit({'type':'response.audio.delta','response_id':'native1','delta':base64.b64encode(pcm).decode()})
        await asyncio.sleep(.03)
        assert sum(e['type']=='pcm' for e in b.browser.events)==count
        worker.cancel(); await asyncio.gather(worker, return_exceptions=True)
        await asyncio.gather(*b.jobs)
    asyncio.run(run())


def test_native_partial_reply_is_not_saved_after_source_deleted(monkeypatch):
    from datetime import datetime
    from app.db import SessionLocal
    from app.models import Message
    monkeypatch.setenv('VOICE_NATIVE_AUDIO','on')
    monkeypatch.setenv('VOICE_TEACHING_TOOLS','off')
    async def run():
        b=Bridge(Browser(),main,new_conv(),'legacy',None);b.context=''
        t=Turn('deleted',0);b.current=t
        await b.save_input(t,'Please repeat that.')
        t.raw_reply='Partial speech';t.cancelled=True
        with SessionLocal() as db:
            msg=db.get(Message,t.user['id']);msg.deleted_at=datetime.now();db.commit()
        await b.save_reply(t,b'\x01\x00'*100)
        with SessionLocal() as db:
            assert db.query(Message).filter_by(conversation_id=b.conv_id,role='assistant').count()==0
        assert not any(e['type']=='done' for e in b.browser.events)
    asyncio.run(run())


def test_native_cancelled_admission_never_plays_buffered_or_late_audio(monkeypatch):
    from test_intent_bridge import bridge, Judge, fragment, cleanup
    monkeypatch.setenv('VOICE_NATIVE_AUDIO', 'on')
    monkeypatch.setenv('VOICE_TEACHING_TOOLS', 'off')
    async def run():
        b=bridge(Judge('reply'))
        await fragment(b,'native-cancel','Please repeat that slowly.')
        t=b.current;b.response_owner=t
        worker=asyncio.create_task(b.provider_events())
        for e in [
            {'type':'response.created','response':{'id':'cancel-native'}},
            {'type':'response.audio_transcript.delta','response_id':'cancel-native','delta':'Hello.'},
            {'type':'response.audio.delta','response_id':'cancel-native','delta':base64.b64encode(b'\x01\x00'*2400).decode()},
        ]:b.cloud.inputs.put_nowait(e)
        for _ in range(100):
            if any(e['type']=='intent_admit' for e in b.browser.events):break
            await asyncio.sleep(.01)
        assert not any(e['type']=='pcm' for e in b.browser.events)
        await b.settle(t)
        assert any(e['type']=='response.cancel' for e in b.cloud.sent)
        await b.handle_browser_control({'type':'intent_ack','turn':t.id,'revision':t.intent_revision,'allowed':False})
        b.cloud.inputs.put_nowait({'type':'response.done','response':{'id':'cancel-native','status':'cancelled'}})
        await asyncio.sleep(.05)
        assert not any(e['type'] in ('pcm','reply_delta','done') for e in b.browser.events)
        worker.cancel();await asyncio.gather(worker,return_exceptions=True)
        await cleanup(b)
    asyncio.run(run())
