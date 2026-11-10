import uuid
from datetime import datetime
import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message


def test_last_heard_is_not_last_generated_and_stale_cursor_ignored():
    from app.tutor.audio import save_sentence, PlaybackCursor, update_playback, resolve_audio_target, AudioTargetRef
    cid = new_conv()
    with SessionLocal() as db:
        msg = Message(conversation_id=cid, role='user', text='Hi'); db.add(msg); db.flush()
        reply = uuid.uuid4().hex
        a = save_sentence(db, reply, 0, 'First.', b'\0\0'*2400, 24000, cid, msg.id)
        b = save_sentence(db, reply, 1, 'Not heard.', b'\0\0'*2400, 24000, cid, msg.id)
        cursor = PlaybackCursor('phone', 'call', a.id, 70, 2, False)
        update_playback(db, cid, cursor)
        update_playback(db, cid, PlaybackCursor('phone', 'call', b.id, 40, 1, False))
        found = resolve_audio_target(db, AudioTargetRef(), 'phone', 'call', cid)
        assert found.sentence_ids == [a.id]
        msg.deleted_at = datetime.now(); db.flush()
        with pytest.raises(ValueError): resolve_audio_target(db, AudioTargetRef(sentence_id=a.id), 'phone', 'call', cid)
        msg.deleted_at = None; db.flush()
        assert resolve_audio_target(db, AudioTargetRef(sentence_id=a.id), 'phone', 'call', cid).sentence_ids == [a.id]


def test_missing_or_partial_target_never_guesses():
    from app.tutor.audio import save_sentence, resolve_audio_target, AudioTargetRef
    cid = new_conv()
    with SessionLocal() as db:
        msg = Message(conversation_id=cid, role='user', text='Hi'); db.add(msg); db.flush()
        row = save_sentence(db, uuid.uuid4().hex, 0, 'Half.', b'\0\0'*2400, 24000, cid, msg.id, complete=False)
        with pytest.raises(ValueError): resolve_audio_target(db, AudioTargetRef(sentence_id=row.id), 'phone', 'call', cid)
        with pytest.raises(ValueError): resolve_audio_target(db, AudioTargetRef(sentence_id='missing'), 'phone', 'call', cid)
        with pytest.raises(ValueError): resolve_audio_target(db, AudioTargetRef(sentence_id=row.id), 'phone', 'call', cid+9999)


def test_wav_failure_never_exposes_partial_final_file(monkeypatch):
    from app import voice, config
    import wave
    name=uuid.uuid4().hex+'.wav'
    original=wave.Wave_write.writeframes
    def broken(self,data):
        original(self,data[:10]); raise OSError('simulated disk failure')
    monkeypatch.setattr(wave.Wave_write,'writeframes',broken)
    with pytest.raises(OSError): voice.write_wav(b'\0\0'*2400,24000,name)
    assert not (config.UPLOAD_DIR/name).exists()


def test_deleting_conversation_removes_derived_sentence_audio():
    from app import manage,config
    from app.tutor.audio import save_sentence,update_playback,PlaybackCursor
    from app.tutor.models import AudioSentence,HeardPosition
    cid=new_conv()
    with SessionLocal() as db:
        msg=Message(conversation_id=cid,role='user',text='Hi');db.add(msg);db.flush()
        row=save_sentence(db,uuid.uuid4().hex,0,'Hello.',b'\0\0'*2400,24000,cid,msg.id)
        sid,path=row.id,config.UPLOAD_DIR/row.file_path
        update_playback(db,cid,PlaybackCursor('delete','call',sid,50,1,False));db.commit()
        manage.delete_conversations(db,[cid])
        db.expire_all()
        assert db.get(AudioSentence,sid) is None
        assert db.get(HeardPosition,('delete','call')) is None
        assert not path.exists()


def test_sentence_download_is_account_scoped_and_crop_is_exact():
    from app import tenant
    from app.db import init_db
    from app.models import Conversation
    from app.tutor.audio import save_sentence
    from app.api.tutor_audio import sentence_audio
    from fastapi import HTTPException
    import wave,io
    ids=[uuid.uuid4().hex,uuid.uuid4().hex]
    with tenant.scope(ids[0]):
        init_db()
        with SessionLocal() as db:
            conv=Conversation(title='private');db.add(conv);db.flush()
            msg=Message(conversation_id=conv.id,role='user',text='Hi');db.add(msg);db.flush()
            row=save_sentence(db,uuid.uuid4().hex,0,'Hi',b'\1\0'*16000,16000,conv.id,msg.id);db.commit();sid=row.id
            response=sentence_audio(sid,100,300,db)
            with wave.open(io.BytesIO(response.body)) as wav:assert wav.getnframes()==3200
    with tenant.scope(ids[1]):
        init_db()
        with SessionLocal() as db:
            with pytest.raises(HTTPException) as error:sentence_audio(sid,db=db)
            assert error.value.status_code==404
