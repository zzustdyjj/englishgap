"""语音里说的话变成完整英文（中文划掉换成英文），以及「练这句」的接口。演示模式，不调用真实模型。"""

import json
import os
import tempfile

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="english_gap_test_"))
os.environ["LLM_MODEL"] = "mock"
os.environ["ACCESS_PASSWORD"] = ""
os.environ["TTS_PROVIDER"] = "browser"

from fastapi.testclient import TestClient  # noqa: E402

from app import correct  # noqa: E402
from app import google_tts  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)

REPLY = {"edits": [{"type": "zh", "original": "我昨天", "replacement": "Yesterday I"},
                   {"type": "error", "original": "go to the park", "replacement": "went to the park"}],
         "english": "Yesterday I went to the park."}


def _model(monkeypatch, reply):
    seen = []
    monkeypatch.setattr(correct.llm, "complete", lambda messages, *a, **k: (seen.append(messages), json.dumps(reply))[1])
    return seen


def test_spoken_chinese_becomes_english(monkeypatch):
    seen = _model(monkeypatch, REPLY)
    out = correct.check("我昨天 go to the park", None, spoken=True)
    assert [e["type"] for e in out["edits"]] == ["zh", "error"]
    assert out["edits"][0]["start"] == 0 and out["edits"][0]["replacement"] == "Yesterday I"
    assert out["english"] == "Yesterday I went to the park."
    assert "zh 中文" in seen[0][0]["content"]
    assert correct.summary(out) == "go to the park → went to the park（错误）"  # 中文换英文不算错，不交给整理


def test_typed_keeps_chinese_and_pure_chinese_voice_is_checked(monkeypatch):
    seen = _model(monkeypatch, REPLY)
    out = correct.check("我昨天 go to the park", None)
    assert [e["type"] for e in out["edits"]] == ["error"] and "zh 中文" not in seen[0][0]["content"]
    assert correct.needs_check("这个周末我打算去爬山")  # 打字的纯中文也要有英文版（不标 zh，只给 english）
    assert correct.needs_check("这个周末我打算去爬山", spoken=True)
    assert not correct.needs_check("😀 ？")


def test_old_message_gets_english_once(monkeypatch):
    from datetime import datetime, timedelta
    from app.db import SessionLocal
    from app.models import Conversation, Message
    with SessionLocal() as db:
        conv = Conversation(title="t")
        db.add(conv); db.flush()
        old = Message(conversation_id=conv.id, role="user", text="项目进度怎么样了 英语怎么说",
                      created_at=datetime.now() - timedelta(days=1))
        new = Message(conversation_id=conv.id, role="user", text="你好")
        db.add_all([old, new]); db.commit()
        old_id, new_id = old.id, new.id
    EN = 'How do I say "How is the project going?" in English?'
    seen = _model(monkeypatch, {"edits": [], "english": EN})
    out = client.post(f"/api/messages/{old_id}/english").json()["correction"]
    assert out == {"edits": [], "english": EN}
    client.post(f"/api/messages/{old_id}/english")  # 已经有了：不再调模型
    assert client.post(f"/api/messages/{new_id}/english").json()["correction"] is None  # 刚发的：纠错还在路上
    assert len(seen) == 1


def test_english_with_chinese_is_dropped(monkeypatch):
    _model(monkeypatch, {"edits": [], "english": "我 went"})
    assert "english" not in correct.check("I go there", None, spoken=True)


def test_practice_is_listening_only(monkeypatch):
    """不打分了：没有评测接口；有语音合成就能用练这句，连读标注照常。"""
    monkeypatch.setattr(google_tts, "enabled", lambda: False)
    monkeypatch.setattr("app.api.practice.tts.enabled", lambda: False)
    assert client.get("/api/status").json()["practice"] is False
    monkeypatch.setattr(google_tts, "enabled", lambda: True)
    assert client.get("/api/status").json()["practice"] is True
    assert client.post("/api/practice/session", json={"text": "Hello there."}).status_code in (404, 405)
    flow = client.get("/api/practice/flow", params={"text": "A lot of people"}).json()
    assert [w["text"] for w in flow["words"]] == ["A", "lot", "of", "people"]


def test_demo_and_user_english_use_google_with_real_slow_speed(monkeypatch):
    calls = []
    monkeypatch.setattr(google_tts, "enabled", lambda: True)
    monkeypatch.setattr(google_tts, "synthesize", lambda text, rate=1.0: calls.append((text, rate)) or google_tts.cache_name(text, rate))
    demo = client.post("/api/practice/tts", json={"text": "Did you get a chance to look at it?", "rate": 0.75}).json()
    assert demo["rate_applied"] is True and demo["audio_url"].endswith(".mp3")
    mine = client.post("/api/tts", json={"text": "How do I say it?", "always": True, "rate": 0.75}).json()
    assert mine["rate_applied"] is True
    assert calls == [("Did you get a chance to look at it?", 0.75), ("How do I say it?", 0.75)]
    # 同一句、同一语速：文件名一样（只合成一次）；换语速是另一份
    assert google_tts.cache_name("Hi.", 1.0) == google_tts.cache_name("Hi.", 1.0) != google_tts.cache_name("Hi.", 0.75)


def test_google_failure_falls_back(monkeypatch):
    monkeypatch.setattr(google_tts, "enabled", lambda: True)
    def boom(text, rate=1.0):
        raise google_tts.GoogleTTSError("down")
    monkeypatch.setattr(google_tts, "synthesize", boom)
    out = client.post("/api/tts", json={"text": "Hello.", "always": True}).json()
    assert out.get("rate_applied") is not True  # 退回平常的 TTS（演示模式下没有服务端合成，返回空）
