"""通话中打字：直接发进这通电话，不经过书生判断；挂断前后的记录都对得上。"""
import asyncio
import json

from test_flow import new_conv
from test_voice_resilience import Browser, Cloud
from test_intent_bridge import Judge
from app import main
from app.db import SessionLocal
from app.models import Conversation, Message


def test_typed_message_goes_into_the_live_call_session():
    async def run():
        from app.realtime_voice_intent import IntentBridge
        cid = new_conv()
        b = IntentBridge(Browser(), main, cid, 'legacy', None)
        b.cloud = Cloud(); b.context = ''; b.judge = Judge('wait'); b.instructions = '规则'
        b.paused = True  # 打字时麦克风是暂停的
        await b.typed_turn('那 extrinsic 呢？给我一个例句')
        turn = b.current
        assert turn.typed and turn.user and not b.judge.calls
        with SessionLocal() as db:
            assert db.get(Message, turn.user['id']).text == '那 extrinsic 呢？给我一个例句'
        assert [e['type'] for e in b.browser.events if e['type'] == 'typed_start']
        kinds = [e['type'] for e in b.cloud.sent]
        item = next(e for e in b.cloud.sent if e['type'] == 'conversation.item.create')
        assert item['item']['role'] == 'user' and item['item']['content'][0]['text'] == '那 extrinsic 呢？给我一个例句'
        assert kinds.index('conversation.item.create') < kinds.index('response.create')
        assert b.response_owner is turn
        assert await b.wait_to_reply(turn)
        # 这一句已经在会话里：之后同步记录时不会再放一遍
        with SessionLocal() as db:
            from app.chat_context import items_after
            assert items_after(db.get(Conversation, cid), 0, b.call_messages) == []
        b.closed = True
        for t in b.jobs: t.cancel()
        await asyncio.gather(*b.jobs, return_exceptions=True)
    asyncio.run(run())


def test_call_start_loads_history_then_marker():
    async def run():
        from app.realtime_voice import Bridge
        cid = new_conv()
        with SessionLocal() as db:
            db.add_all([Message(conversation_id=cid, role='user', text='quaint 是什么意思'),
                        Message(conversation_id=cid, role='assistant', text='古雅别致。')])
            db.commit()
        b = Bridge(Browser(), main, cid, 'legacy', None)
        b.cloud = Cloud()
        await b.load_history()
        texts = [e['item']['content'][0]['text'] for e in b.cloud.sent]
        assert texts == ['quaint 是什么意思', '古雅别致。', '（以下是这次通话）', '好的。']
        assert b.history_upto > 0
        # 通话中别处新增的一问一答按顺序追加
        with SessionLocal() as db:
            db.add_all([Message(conversation_id=cid, role='user', text='打字问的'),
                        Message(conversation_id=cid, role='assistant', text='打字的回答')])
            db.commit()
        b.cloud.sent.clear()
        await b.sync_history()
        assert [e['item']['content'][0]['text'] for e in b.cloud.sent] == ['打字问的', '打字的回答']
        b.cloud.sent.clear()
        await b.sync_history()
        assert b.cloud.sent == []
    asyncio.run(run())


def test_screenshot_in_call_goes_into_the_session_with_vad_paused(monkeypatch):
    import io
    from PIL import Image
    from fastapi.testclient import TestClient
    from test_flow import client
    from app.realtime_voice_intent import IntentBridge
    from app import chat_context
    monkeypatch.setattr(chat_context, 'describe_images', lambda message_id: None)
    cid = new_conv()
    buf = io.BytesIO(); Image.new('RGB', (40, 20), 'white').save(buf, format='PNG')
    saved = client.post(f'/api/conversations/{cid}/call-input', data={'text': '图里这个词？'},
                        files={'images': ('a.png', buf.getvalue(), 'image/png')})
    assert saved.status_code == 200
    mid = saved.json()['message']['id']
    async def run():
        b = IntentBridge(Browser(), main, cid, 'legacy', None)
        b.cloud = Cloud(); b.context = ''; b.judge = Judge('wait'); b.instructions = '规则'; b.paused = True
        await b.typed_turn('图里这个词？', mid)
        kinds = [e['type'] for e in b.cloud.sent]
        updates = [e['session'].get('turn_detection', 'unset') for e in b.cloud.sent if e['type'] == 'session.update' and 'turn_detection' in e['session']]
        assert updates[0] is None and updates[1] and updates[1]['create_response'] is False  # 塞图时关掉自动断句，之后恢复
        assert kinds.index('input_image_buffer.append') < kinds.index('input_audio_buffer.commit') < kinds.index('conversation.item.create')
        item = next(e for e in b.cloud.sent if e['type'] == 'conversation.item.create')
        assert item['item']['content'][0]['text'].startswith('图里这个词？') and '附图1' in item['item']['content'][0]['text']
        assert mid in b.call_messages
        # 同一条消息不能再发一次
        await b.typed_turn('', mid)
        assert any(e['type'] == 'turn_error' for e in b.browser.events)
        b.closed = True
        for t in b.jobs: t.cancel()
        await asyncio.gather(*b.jobs, return_exceptions=True)
    asyncio.run(run())
