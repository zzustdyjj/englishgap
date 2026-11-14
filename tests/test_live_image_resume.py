from test_flow import client,new_conv,PNG
from test_voice_resilience import Browser
from app import main,realtime_voice
from app.db import SessionLocal
from app.models import Message,Conversation


def test_old_screenshot_keeps_text_context_without_disabling_live(monkeypatch):
    cid=new_conv()
    # No file needed: live text context must not re-read old image binaries.
    with SessionLocal() as db:
        db.add_all([Message(conversation_id=cid,role='user',text='图中这个词什么意思？',image_path='old-missing.jpg',image_text='lowball offer'),
                    Message(conversation_id=cid,role='assistant',text='lowball offer 是偏低的报价。')]);db.commit()
    b=realtime_voice.Bridge(Browser(),main,cid,'legacy',None)
    result=b.prepare()
    assert result is not None
    assert 'lowball offer' in result and '图中这个词什么意思' in result
    assert 'image_url' not in result and 'data:image' not in result
    assert '截图原图' in result


def test_upload_history_still_carries_images(monkeypatch):
    cid=new_conv()
    from app import config
    (config.UPLOAD_DIR/'image-resume-test.png').write_bytes(PNG)
    with SessionLocal() as db:
        db.add(Message(conversation_id=cid,role='user',text='请看截图',image_path='image-resume-test.png'));db.commit()
        history=main._chat_history(db.get(Conversation,cid),voice_mode=True)
        assert any(p.get('type')=='image_url' for m in history if isinstance(m['content'],list) for p in m['content'])
