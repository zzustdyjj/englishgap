import asyncio
from datetime import datetime
from test_flow import client, new_conv
from app import learning_notes as notes
from app.db import SessionLocal
from app.models import Message


def test_note_validation():
    assert notes.normalize({'type':None,'point':None,'extra':['invented']}) is None
    assert notes.normalize({'type':'单词','point':'freezing','extra':['区别 frozen。']})['point']=='freezing'
    assert notes.normalize({'type':'单词','point':'[播放:1]','extra':[]}) is None


def test_extra_removes_repeated_example_but_preserves_new_explanation():
    note={'type':'表达','point':'charge my phone','extra':[
        "I'm charging my phone right now.（我正在给手机充电。）",
        'My phone is charging.（手机正在充电。）',
        "I'm charging my phone 强调人的动作；My phone is charging 描述手机状态。"]}
    result=notes.remove_repeated_examples(note,"你可以说 I'm charging my phone right now。")
    assert result['extra']==note['extra'][1:]


def pair():
    with SessionLocal() as db:
        cid=new_conv()
        u=Message(conversation_id=cid,role='user',text='freezing 什么意思？')
        a=Message(conversation_id=cid,role='assistant',text='Freezing means very cold.',audio_path='native.wav')
        db.add_all([u,a]);db.commit()
        return u.id,a.id


def test_notes_preserve_spoken_text_and_invalidate_deleted_source(monkeypatch):
    monkeypatch.setenv('VOICE_LEARNING_NOTES','on')
    u,a=pair()
    monkeypatch.setattr(notes,'analyze',lambda payload:{'type':'单词','point':'freezing','extra':['Frozen 指冻住的状态。']})
    result=notes.generate(u,a)
    assert result['markers']==[{'kind':'gap','category':'单词','text':'freezing','candidate':True}]
    assert '拓展：' in result['text']
    with SessionLocal() as db:
        row=db.get(Message,a)
        assert row.text=='Freezing means very cold.' and row.audio_path=='native.wav'
        db.get(Message,u).deleted_at=datetime.now();db.commit()
        from app.serializers import message_out
        assert message_out(row)['markers']==[]


def test_late_note_does_not_survive_rewrite(monkeypatch):
    monkeypatch.setenv('VOICE_LEARNING_NOTES','on')
    u,a=pair()
    def analyze(payload):
        with SessionLocal() as db:
            db.get(Message,u).text='different question';db.get(Message,u).revision+=1;db.commit()
        return {'type':'单词','point':'freezing','extra':[]}
    monkeypatch.setattr(notes,'analyze',analyze)
    assert notes.generate(u,a) is None


def test_correction_starts_after_judge_before_reply_admission(monkeypatch):
    from test_intent_bridge import bridge,Judge,fragment,cleanup
    async def run():
        b=bridge(Judge('reply'));called=[]
        async def correction(turn,context):called.append(turn.transcript)
        b.correction=correction
        await fragment(b,'early-fix','Yesterday he go home.')
        await asyncio.sleep(0)
        assert called==['Yesterday he go home.']
        assert not b.current.intent.committed
        await cleanup(b)
    asyncio.run(run())
