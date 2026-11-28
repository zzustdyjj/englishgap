import base64
import json
import pytest
from test_flow import client, new_conv
from app import omni_output as omni
from app.db import SessionLocal
from app.models import Message


def test_images_belong_to_latest_attachment_turn(monkeypatch):
    monkeypatch.setattr(omni, 'image_bytes', lambda url: url.encode())
    def picture(name): return {'type':'image_url','image_url':{'url':name}}
    history=[{'role':'user','content':[picture('old-game')]},
             {'role':'assistant','content':'Old game answer'},
             {'role':'user','content':[picture('browser'),picture('browser-2'),{'type':'text','text':'第二句？'}]}]
    for followup in ([], [{'role':'assistant','content':'Wrong game answer'},
                          {'role':'user','content':'你看新图了吗？'}]):
        instructions,latest,images=omni.prepare(history+followup)
        assert images==[b'browser',b'browser-2']
        assert '旧图未附上' in instructions
        assert '以本次附图为准' in instructions
    with pytest.raises(omni.OutputError):
        omni.prepare([{'role':'user','content':[picture(str(i)) for i in range(4)]}])


def test_native_protocol_requires_complete_audio(monkeypatch):
    monkeypatch.setattr(omni.config,'REALTIME_API_URL','wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime')
    monkeypatch.setattr(omni.config,'REALTIME_MODEL','test')
    class Socket:
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def send(self,data): sent.append(json.loads(data))
        def recv(self,**kwargs): return json.dumps(next(events))
    sent=[]
    events=iter([{'type':'session.created'},{'type':'session.updated'},
                 {'type':'response.audio_transcript.delta','delta':'Hello.'},
                 {'type':'response.audio.delta','delta':base64.b64encode(bytes(100)).decode()},
                 {'type':'response.done','response':{'status':'completed'}}])
    monkeypatch.setattr(omni,'connect',lambda *a,**kw:Socket())
    result=list(omni.stream([{'role':'user','content':'Hello'}]))
    assert [kind for kind,value in result]==['text','pcm','complete']
    assert any(e['type']=='conversation.item.create' for e in sent)
    events=iter([{'type':'session.created'},{'type':'session.updated'},
                 {'type':'response.audio_transcript.delta','delta':'Partial'},
                 {'type':'response.done','response':{'status':'failed'}}])
    with pytest.raises(omni.OutputError): list(omni.stream([{'role':'user','content':'Hi'}]))


def fake_stream(history):
    yield 'text','It is very cold.'
    yield 'pcm',bytes(200)
    yield 'complete',None


def test_submitted_text_saves_original_audio(monkeypatch):
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT','on')
    monkeypatch.setattr(omni,'stream',fake_stream);monkeypatch.setattr(omni,'stream_context',fake_stream)
    cid=new_conv()
    response=client.post(f'/api/conversations/{cid}/messages/stream',data={'text':'cold means what?','voice':'true'})
    assert response.status_code==200
    with SessionLocal() as db:
        msgs=db.query(Message).filter_by(conversation_id=cid).order_by(Message.id).all()
        assert msgs[-1].text=='It is very cold.' and msgs[-1].audio_path


def test_failed_audio_is_not_cached(monkeypatch):
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT','on')
    def fail(history):
        yield 'text','Partial answer'
        yield 'pcm',bytes(200)
        raise omni.OutputError('failed')
    monkeypatch.setattr(omni,'stream',fail);monkeypatch.setattr(omni,'stream_context',fail)
    cid=new_conv()
    response=client.post(f'/api/conversations/{cid}/messages/stream',data={'text':'test','voice':'true'})
    assert 'error' in response.text
    with SessionLocal() as db:
        m=db.query(Message).filter_by(conversation_id=cid,role='assistant').one()
        assert m.text=='Partial answer' and m.audio_path is None


def test_deleted_input_cannot_receive_answer(monkeypatch):
    from datetime import datetime
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT','on')
    cid=new_conv()
    def changed(history):
        yield 'text','Old answer'
        with SessionLocal() as db:
            u=db.query(Message).filter_by(conversation_id=cid,role='user').one()
            u.deleted_at=datetime.now();db.commit()
        yield 'pcm',bytes(200)
        yield 'complete',None
    monkeypatch.setattr(omni,'stream',changed);monkeypatch.setattr(omni,'stream_context',changed)
    client.post(f'/api/conversations/{cid}/messages/stream',data={'text':'test','voice':'true'})
    with SessionLocal() as db:assert db.query(Message).filter_by(conversation_id=cid,role='assistant').count()==0


def test_old_endpoints_do_not_generate_tts(monkeypatch):
    from test_flow import WAV
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT','on')
    monkeypatch.setattr(omni,'stream',fake_stream);monkeypatch.setattr(omni,'stream_context',fake_stream)
    cid=new_conv()
    result=client.post(f'/api/conversations/{cid}/messages',data={'text':'hello there'}).json()
    assert result['assistant']['audio_url']
    for path in ['voice','voice/stream']:
        assert client.post(f'/api/conversations/{cid}/{path}',files={'audio':('voice.wav',WAV,'audio/wav')}).status_code==400
    assert client.post('/api/tts/stream',json={'text':'Hi'}).status_code==400


def test_unified_scope_uses_authenticated_account(monkeypatch):
    from contextlib import contextmanager
    monkeypatch.setenv('VOICE_UNIFIED_OUTPUT','on')
    monkeypatch.setattr(omni.config,'ACCOUNTS_ENABLED',True)
    monkeypatch.setattr(omni.tenant,'owner',lambda:'someone')
    class DB:
        def execute(self,*args):return self
        def fetchone(self):return {'username':name}
    @contextmanager
    def database():yield DB()
    monkeypatch.setattr(omni.accounts,'database',database)
    for name,expected in [('first001',True),('cheng',True),('mma',False),('sunny',False),('newuser',False)]:
        assert omni.enabled()==expected
