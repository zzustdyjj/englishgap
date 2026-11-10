import uuid
import pytest
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message
from app import voice,config,llm


def recording(db,cid,text='Wait me a minute.'):
    msg=Message(conversation_id=cid,role='user',text=text,audio_path=voice.write_wav(b'\0\x10'*16000,16000))
    db.add(msg);db.flush();return msg


def request(mid,consent,cid,purpose='pronunciation_check'):
    from app.tutor.audio_analysis import AudioAnalysisRequest
    return AudioAnalysisRequest(purpose,f'user:{mid}',('stress','intonation'),consent,cid)


def test_wrong_recording_or_missing_audio_cannot_be_evidence():
    from app.tutor.audio_analysis import analyze_audio
    cid,other=new_conv(),new_conv()
    with SessionLocal() as db:
        src=recording(db,cid);consent=recording(db,other,'点评我的发音')
        with pytest.raises(ValueError):analyze_audio(db,request(src.id,consent.id,other))
        consent=recording(db,cid,'点评我的发音');src.audio_path=None
        with pytest.raises(ValueError):analyze_audio(db,request(src.id,consent.id,cid))


def test_analysis_uses_audio_preserves_original_and_requires_confirmation(monkeypatch):
    from app.tutor.audio_analysis import analyze_audio,confirm_transcript
    seen=[]
    def answer(messages,model=None):
        seen.append(messages)
        return '{"claims":[],"evidence_spans":[],"uncertainty":"介词可能未发出，不能当作识别错误纠正","transcript_candidates":["Wait me a minute."]}'
    monkeypatch.setattr(llm,'complete',answer)
    cid=new_conv()
    with SessionLocal() as db:
        src=recording(db,cid);consent=recording(db,cid,'刚刚识别对了吗')
        result=analyze_audio(db,request(src.id,consent.id,cid,'transcript_confirmation'))
        assert any(p['type']=='input_audio' for p in seen[0][-1]['content'])
        assert src.text=='Wait me a minute.'
        with pytest.raises(ValueError):confirm_transcript(db,result.analysis_id,'Wait for me a minute.',consent.id)
        confirmation=recording(db,cid,'对，我说的就是 Wait me a minute.')
        row=confirm_transcript(db,result.analysis_id,'Wait me a minute.',confirmation.id)
        assert row.resolved_transcript=='Wait me a minute.' and src.text=='Wait me a minute.'


def test_corrupt_audio_returns_uncertainty_without_model_call(monkeypatch):
    from app.tutor.audio_analysis import analyze_audio
    monkeypatch.setattr(llm,'complete',lambda *a,**k:pytest.fail('must not upload corrupt audio'))
    cid=new_conv()
    with SessionLocal() as db:
        src=recording(db,cid);(config.UPLOAD_DIR/src.audio_path).write_bytes(b'bad wave')
        consent=recording(db,cid,'请检查发音')
        result=analyze_audio(db,request(src.id,consent.id,cid))
        assert result.uncertainty and not result.claims


def test_alignment_is_lazy_exact_and_never_guesses_boundaries(monkeypatch):
    from app.tutor.audio_analysis import align_words,quote_span
    from app.tutor.audio import save_sentence
    from app import clips
    cid=new_conv()
    with SessionLocal() as db:
        src=recording(db,cid)
        row=save_sentence(db,uuid.uuid4().hex,0,'Wait for me.',b'\0\x10'*24000,24000,cid,src.id)
        calls=[]
        def recognize(*args):
            calls.append(1);return [{'t':'Wait','b':0,'e':.3},{'t':'for','b':.3,'e':.5},{'t':'me','b':.5,'e':.9}]
        monkeypatch.setattr(clips,'enabled',lambda:True);monkeypatch.setattr(clips,'_recognize',recognize)
        alignment=align_words(db,row.id)
        assert quote_span(alignment,'for')==(260,540)
        assert align_words(db,row.id)==alignment and len(calls)==1
        with pytest.raises(ValueError):quote_span(alignment,'missing')
        with pytest.raises(ValueError):quote_span(alignment+alignment,'for')


def test_audio_guidance_does_not_authorize_unrelated_pronunciation_gap():
    from app.tutor.evidence import LearningEvent,record_learning_event,allow_extracted_item
    from app.models import Conversation
    cid=new_conv()
    with SessionLocal() as db:
        a,b=recording(db,cid),recording(db,cid,'Other words')
        consent=recording(db,cid,'检查第一句')
        record_learning_event(db,LearningEvent(uuid.uuid4().hex,'explained',consent.id,audio_ref=a.id,origin='pronunciation',consent_scope='explicit'))
        conv=db.get(Conversation,cid)
        item={'category':'发音','encounter':{'audio_ref':2}}
        assert not allow_extracted_item(db,conv,item,{1:a.audio_path,2:b.audio_path})
        item['encounter']['audio_ref']=1
        assert allow_extracted_item(db,conv,item,{1:a.audio_path})


def test_delete_during_analysis_cannot_recreate_evidence(monkeypatch):
    from app.tutor.audio_analysis import analyze_audio
    from app.tutor.models import AudioAnalysis
    from app import manage
    from sqlalchemy import select
    cid=new_conv()
    with SessionLocal() as db:
        src=recording(db,cid);consent=recording(db,cid,'检查发音');db.commit()
        def answer(*args,**kwargs):
            with SessionLocal() as other:manage.delete_conversations(other,[cid])
            return '{"claims":["A claim"]}'
        monkeypatch.setattr(llm,'complete',answer)
        with pytest.raises(ValueError):analyze_audio(db,request(src.id,consent.id,cid))
        assert not list(db.scalars(select(AudioAnalysis).where(AudioAnalysis.conversation_id==cid)))
