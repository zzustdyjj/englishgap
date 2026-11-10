import json
import uuid
import asyncio
from test_flow import client, new_conv
from test_realtime_voice import Provider
from app import realtime_voice, config
from app.db import SessionLocal
from app.models import Message
from app.tutor.features import set_feature
from app.tutor.audio import save_sentence


def test_action_failure_does_not_end_call(monkeypatch):
    from types import SimpleNamespace
    from app.tutor.live import LiveTutor
    from app.tutor.execution import ExecutionState
    from app.tutor.planner import validate_plan
    from app.tutor.contracts import RequestContext
    from datetime import datetime, timezone
    from app import tts
    cid=new_conv();events=[]
    async def send(kind, turn, **data):events.append((kind,data))
    with SessionLocal() as db:
        msg=Message(conversation_id=cid,role='user',text='重新示范');db.add(msg);db.flush()
        ctx=RequestContext('failure',msg.text,msg.id,cid,'call','phone',None,datetime.now(timezone.utc))
        plan=validate_plan(db,{'steps':[{'kind':'redemonstrate','text':'Hello.'}]},ctx)
        db.commit()
    tutor=LiveTutor(SimpleNamespace(send=send,conv_id=cid))
    tutor.turn=SimpleNamespace(cancelled=False);tutor.ctx=ctx;tutor.execution=ExecutionState(plan)
    monkeypatch.setattr(tts,'enabled',lambda:True)
    def fail(text):raise RuntimeError('provider unavailable')
    monkeypatch.setattr(tts,'stream_pcm',fail)
    asyncio.run(tutor.advance())
    assert tutor.execution.status=='failed'
    assert events[-1][0]=='tutor_state' and events[-1][1]['status']=='failed'


class ToolProvider(Provider):
    tool_name='tutor_action'
    arguments={'steps':[{'kind':'replay','rate':0.75,'repeat':2},{'kind':'wait'}]}
    async def send(self, raw):
        event=json.loads(raw)
        if event['type']=='input_audio_buffer.append':
            self.frames+=1
            if self.frames==1:
                await self.events.put({'type':'input_audio_buffer.speech_started','item_id':'input1','audio_start_ms':0})
            if self.frames==3:
                for e in [
                    {'type':'input_audio_buffer.speech_stopped','item_id':'input1','audio_end_ms':300},
                    {'type':'conversation.item.input_audio_transcription.completed','item_id':'input1','transcript':'最后一句慢放两遍，不解释，等我回答'},
                    {'type':'response.created','response':{'id':'reply1'}},
                    {'type':'response.text.delta','response_id':'reply1','delta':'Unwanted preface'},
                    {'type':'response.function_call_arguments.done','response_id':'reply1','call_id':'call1','name':self.tool_name,
                     'arguments':json.dumps(self.arguments)},
                    {'type':'response.done','response':{'id':'reply1','status':'completed'}}]:
                    await self.events.put(e)
        else:
            await super().send(raw)


def test_realtime_tool_replays_twice_then_waits_without_preface(monkeypatch):
    monkeypatch.setattr(config,'REALTIME_MODEL','qwen3.8-omni-flash-realtime')
    monkeypatch.setattr(config,'REALTIME_API_URL','wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(realtime_voice,'connect',lambda *a,**k:ToolProvider())
    cid=new_conv()
    with SessionLocal() as db:
        set_feature(db,'audio_control',True)
        msg=Message(conversation_id=cid,role='user',text='weather');db.add(msg);db.flush()
        sentence=save_sentence(db,uuid.uuid4().hex,0,'It was freezing.',b'\0\0'*2400,24000,cid,msg.id)
        db.commit();sid=sentence.id
    try:
        with client.websocket_connect(f'/api/conversations/{cid}/voice/live',headers={'origin':'http://testserver'}) as ws:
            ws.send_json({'type':'start','device_id':'phone'})
            assert ws.receive_json()['type']=='ready'
            ws.send_json({'type':'playback','sentence_id':sid,'offset_ms':100,'sequence':1,'ended':True})
            for _ in range(3):ws.send_bytes(b'\x00\x10'*1600)
            events=[]
            def until_step():
                while True:
                    e=ws.receive_json();events.append(e)
                    if e['type']=='tutor_step':return e
                    assert e['type']!='error',e
            first=until_step()
            assert first['kind']=='replay' and first['rate']==0.75
            assert not any(e['type'] in {'pcm','sentence'} for e in events)
            ws.send_json({'type':'tutor_ack','plan_id':first['plan_id'],'step_id':first['step_id'],'revision':first['revision'],'status':'ended'})
            second=until_step();assert second['step_id']!=first['step_id']
            ws.send_json({'type':'tutor_ack','plan_id':second['plan_id'],'step_id':second['step_id'],'revision':second['revision'],'status':'ended'})
            assert until_step()['kind']=='wait'
    finally:
        with SessionLocal() as db:set_feature(db,'audio_control',False);db.commit()


def test_explicit_pronunciation_request_analyzes_owned_previous_recording(monkeypatch):
    from app import llm,voice
    from app.tutor.models import AudioAnalysis,LearningEvidence
    from sqlalchemy import select
    class AnalysisProvider(ToolProvider):
        tool_name='analyze_audio'
        arguments={'purpose':'pronunciation_check','target':'previous_user','requested_aspects':['stress']}
    monkeypatch.setattr(config,'REALTIME_MODEL','qwen3.8-omni-flash-realtime')
    monkeypatch.setattr(config,'REALTIME_API_URL','wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(realtime_voice,'connect',lambda *a,**k:AnalysisProvider())
    seen=[]
    def complete(messages,model=None):
        if isinstance(messages[-1]['content'],list) and any(p['type']=='input_audio' for p in messages[-1]['content']):
            seen.append(messages);return '{"claims":["重音可放在 freezing。"],"uncertainty":"仅供学习参考"}'
        return '{}'
    monkeypatch.setattr(llm,'complete',complete)
    cid=new_conv()
    with SessionLocal() as db:
        set_feature(db,'audio_control',True);set_feature(db,'voice_evidence',True)
        msg=Message(conversation_id=cid,role='user',text='It was freezing.',audio_path=voice.write_wav(b'\0\x10'*16000,16000))
        db.add(msg);db.commit();mid=msg.id
    try:
        with client.websocket_connect(f'/api/conversations/{cid}/voice/live',headers={'origin':'http://testserver'}) as ws:
            ws.send_json({'type':'start','device_id':'phone'});ws.receive_json()
            for _ in range(3):ws.send_bytes(b'\0\x10'*1600)
            events=[]
            while True:
                ev=ws.receive_json();events.append(ev)
                assert ev['type']!='error',ev
                if ev['type']=='tutor_step':break
            assert ev['kind']=='explain' and 'freezing' in ev['text']
            assert len(seen)==1
        with SessionLocal() as db:
            analysis=db.scalar(select(AudioAnalysis).where(AudioAnalysis.conversation_id==cid))
            assert analysis.target_audio_id==f'user:{mid}'
            assert db.get(LearningEvidence,analysis.id).payload['audio_ref']==mid
    finally:
        with SessionLocal() as db:
            set_feature(db,'audio_control',False);set_feature(db,'voice_evidence',False);db.commit()


def test_explicit_rate_uses_pitch_preserving_file_playback(monkeypatch):
    from app import tts
    from app.tutor.preferences import apply_preference, PreferencePatch
    from app.tutor.contracts import RequestContext
    from datetime import datetime, timezone
    monkeypatch.setattr(config,'REALTIME_MODEL','qwen3.8-omni-flash-realtime')
    monkeypatch.setattr(config,'REALTIME_API_URL','wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(realtime_voice,'connect',lambda *a,**k:Provider())
    monkeypatch.setattr(tts,'enabled',lambda:True)
    monkeypatch.setattr(tts,'stream_pcm',lambda text:iter([b'\0\0'*2400]))
    cid=new_conv()
    with SessionLocal() as db:
        set_feature(db,'audio_control',True);set_feature(db,'preferences',True)
        msg=Message(conversation_id=cid,role='user',text='以后慢一点');db.add(msg);db.flush()
        ctx=RequestContext('rate',msg.text,msg.id,cid,None,'phone',None,datetime.now(timezone.utc))
        apply_preference(db,PreferencePatch(uuid.uuid4().hex,msg.id,'persistent',{'speech_rate':0.75}),ctx);db.commit()
    try:
        with client.websocket_connect(f'/api/conversations/{cid}/voice/live',headers={'origin':'http://testserver'}) as ws:
            ws.send_json({'type':'start','device_id':'phone'});ws.receive_json()
            for _ in range(3):ws.send_bytes(b'\x00\x10'*1600)
            events=[]
            while not any(e['type']=='done' for e in events):events.append(ws.receive_json())
            audio=next(e for e in events if e['type']=='sentence_audio')
            assert audio.get('playback') and audio['rate']==0.75
            assert not any(e['type']=='pcm' for e in events)
    finally:
        with SessionLocal() as db:
            from app.tutor.models import PreferenceOperation
            db.query(PreferenceOperation).filter(PreferenceOperation.source_message_id==ctx.source_message_id).delete()
            set_feature(db,'audio_control',False);set_feature(db,'preferences',False);db.commit()
