"""一张打不开的图（比如被标成 JPG 的 HEIC 照片）不能让之后整段对话都报错。"""
from test_flow import client, new_conv, ask, PNG
from app import config, llm, main
from app.db import SessionLocal
from app.models import Conversation, Message

# iPhone 相册照片的开头：ISO Media / HEIF，PIL 认不出
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 64


def test_heic_upload_is_rejected_with_a_clear_message():
    cid = new_conv()
    r = client.post(f"/api/conversations/{cid}/messages", data={"text": "图里什么意思"},
                    files={"image": ("photo.jpg", HEIC, "image/jpeg")})
    assert r.status_code == 400
    assert "HEIC" in r.json()["detail"]


def test_broken_image_already_in_history_is_skipped_not_fatal():
    cid = new_conv()
    (config.UPLOAD_DIR / "broken-heic.jpg").write_bytes(HEIC)
    with SessionLocal() as db:
        db.add_all([Message(conversation_id=cid, role="user", text="图片中 3 和 4 是什么意思", image_path="broken-heic.jpg"),
                    Message(conversation_id=cid, role="assistant", text="（没看清）")])
        db.commit()
        history = main._chat_history(db.get(Conversation, cid))
    parts = [p for m in history if isinstance(m["content"], list) for p in m["content"]]
    assert not any(p.get("type") == "image_url" for p in parts)
    assert any(p.get("text") == llm.BROKEN_IMAGE_TEXT for p in parts)
    # 之后照常聊天
    assert ask(cid, "你好用英语怎么说").status_code == 200


def test_good_image_still_attached():
    (config.UPLOAD_DIR / "good.png").write_bytes(PNG)
    assert llm.image_part(config.UPLOAD_DIR / "good.png")["type"] == "image_url"
    assert llm.image_part(config.UPLOAD_DIR / "missing.png")["type"] == "text"
