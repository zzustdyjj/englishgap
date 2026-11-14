import asyncio
from types import SimpleNamespace

from test_flow import client
from test_voice_resilience import Browser
from app.realtime_voice import Turn
from app.realtime_voice_intent import IntentBridge


def test_intent_marker_kind_reaches_browser():
    async def run():
        b = IntentBridge(Browser(), SimpleNamespace(), 1, 'legacy', None)
        turn = Turn('input', 0)
        turn.intent = SimpleNamespace()
        turn.intent_revision = 4
        for kind in ('gap', 'review', 'play', 'clip'):
            await b.send('marker', turn, kind=kind, text='example')
            assert b.browser.events[-1] == dict(type='marker', turn=turn.id,
                revision=4, kind=kind, text='example')
    asyncio.run(run())


def test_reply_failure_has_safe_location_and_clear_notice(caplog):
    async def run():
        b = IntentBridge(Browser(), SimpleNamespace(), 1, 'legacy', None)
        turn = Turn('input', 0)
        turn.user = {'id': 1}
        turn.user_ready.set()
        async def admitted(t): return True
        async def failed_reply(t):
            raise TypeError('PRIVATE_TRANSCRIPT_AND_API_KEY')
        b.wait_to_reply = admitted
        b.reply = failed_reply
        await b.respond(turn)
        event = b.browser.events[-1]
        assert event['type'] == 'turn_error'
        assert '服务端' in event['detail'] and '已保存' in event['detail']
        assert turn.done and not b.closed
        assert 'phase=reply' in caplog.text
        assert 'failed_reply' in caplog.text and 'TypeError' in caplog.text
        assert b.call_id in caplog.text and turn.id in caplog.text
        assert 'PRIVATE_TRANSCRIPT_AND_API_KEY' not in caplog.text
    asyncio.run(run())
