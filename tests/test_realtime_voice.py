import asyncio
import json

import pytest
from starlette.websockets import WebSocketDisconnect
from test_flow import client, new_conv
from app import config, realtime_voice


class Provider:
    def __init__(self):
        self.events = asyncio.Queue()
        self.frames = 0
        self.events.put_nowait({'type':'session.created', 'session':{'model':'qwen3.8-omni-flash-realtime'}})

    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass
    async def recv(self): return json.dumps(await self.events.get())
    async def send(self, raw):
        event = json.loads(raw)
        if event['type'] == 'session.update':
            if 'turn_detection' in event['session']:
                assert event['session']['modalities'] == ['text']
                assert event['session']['turn_detection']['type'] in ('server_vad','semantic_vad_ec')
            self.events.put_nowait({'type':'session.updated','session':event['session']})
        if event['type'] == 'input_audio_buffer.append':
            self.frames += 1
            if self.frames == 1:
                self.events.put_nowait({'type':'input_audio_buffer.speech_started','item_id':'input1','audio_start_ms':0})
            elif self.frames == 3:
                for e in [
                    {'type':'input_audio_buffer.speech_stopped','item_id':'input1','audio_end_ms':300},
                    {'type':'conversation.item.input_audio_transcription.completed','item_id':'input1','transcript':'I want split the bill.'},
                ]: self.events.put_nowait(e)
        if event['type']=='response.create':
                for e in [
                    {'type':'response.created','response':{'id':'reply1'}},
                    {'type':'response.text.delta','response_id':'reply1','delta':'You can say: I want to split the bill. [GAP:表达:split the bill]'},
                    {'type':'response.done','response':{'id':'reply1','status':'completed'}},
                ]: self.events.put_nowait(e)


def test_live_turn_saves_input_reply_and_markers(monkeypatch):
    monkeypatch.setattr(config, 'REALTIME_MODEL', 'qwen3.8-omni-flash-realtime')
    monkeypatch.setattr(config, 'REALTIME_API_URL', 'wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(realtime_voice, 'connect', lambda *a, **k: Provider())
    cid = new_conv()
    with client.websocket_connect(f'/api/conversations/{cid}/voice/live', headers={'origin':'http://testserver'}) as ws:
        ws.send_json({'type':'start','listen':None,'pos':None})
        assert ws.receive_json()['type'] == 'ready'
        for _ in range(3): ws.send_bytes(b'\x00\x10' * 1600)
        events=[]
        while not any(e['type']=='done' for e in events): events.append(ws.receive_json())
        done=next(e for e in events if e['type']=='done')
        assert done['user']['text']=='I want split the bill.'
        assert done['user']['audio_url']
        assert done['assistant']['markers']==[{'kind':'gap','category':'表达','text':'split the bill'}]
        assert any(e['type']=='speech_start' for e in events)
        assert any(e['type']=='speech_stop' for e in events)
    messages=client.get(f'/api/conversations/{cid}').json()['messages']
    assert len(messages)==2


def test_live_rejects_cross_origin_before_provider(monkeypatch):
    monkeypatch.setattr(config, 'REALTIME_MODEL', 'qwen3.8-omni-flash-realtime')
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/api/conversations/1/voice/live',headers={'origin':'https://evil.example'}): pass


def test_provider_url_never_allows_credentials_to_arbitrary_hosts():
    with pytest.raises(ValueError): realtime_voice.provider_url('wss://evil.example/x','model')
    assert realtime_voice.provider_url('wss://a.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime','qwen3.8-omni-flash-realtime').endswith('?model=qwen3.8-omni-flash-realtime')


def test_live_rejects_missing_or_wrong_account(monkeypatch):
    monkeypatch.setattr(config, 'ACCOUNTS_ENABLED', True)
    for identity in (None, {'id':'owner'}):
        monkeypatch.setattr(realtime_voice.accounts, 'current', lambda token: identity)
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('/api/conversations/1/voice/live?account=another',headers={'origin':'http://testserver'}): pass


def test_slow_correction_does_not_hold_reply(monkeypatch):
    import threading
    gate=threading.Event()
    started=threading.Event()
    def slow(*args):
        started.set()
        gate.wait(5)
        return None
    monkeypatch.setattr(realtime_voice.correct,'check',slow)
    monkeypatch.setattr(realtime_voice.correct,'needs_check',lambda text,spoken=False:True)
    try:
        test_live_turn_saves_input_reply_and_markers(monkeypatch)
        assert started.is_set()
        assert not gate.is_set()
    finally: gate.set()


def test_invalid_pcm_ends_with_visible_error(monkeypatch):
    monkeypatch.setattr(config,'REALTIME_MODEL','qwen3.8-omni-flash-realtime')
    monkeypatch.setattr(config,'REALTIME_API_URL','wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(realtime_voice,'connect',lambda *a,**k:Provider())
    cid=new_conv()
    with client.websocket_connect(f'/api/conversations/{cid}/voice/live',headers={'origin':'http://testserver'}) as ws:
        ws.send_json({'type':'start'})
        assert ws.receive_json()['type']=='ready'
        ws.send_bytes(b'odd')
        assert ws.receive_json()['type']=='error'
