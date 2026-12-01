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
from app import config, tts  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)

REPLY = {"edits": [{"type": "zh", "original": "我昨天", "replacement": "Yesterday I"},
                   {"type": "error", "original": "go to the park", "replacement": "went to the park"}],
         "english": "Yesterday I went to the park."}


def _model(monkeypatch, reply):
    seen = []
    monkeypatch.setattr(correct.llm, "complete", lambda messages, *a, **k: (seen.append(messages), json.dumps(reply))[1])
    return seen


def test_spoken_chinese_is_not_struck_out(monkeypatch):
    # 说的和打的一样：中文不划掉，只标英文里的错；整句英文放在 english，显示在消息下面
    seen = _model(monkeypatch, REPLY)
    out = correct.check("我昨天 go to the park", None, spoken=True)
    assert [e["type"] for e in out["edits"]] == ["error"]
    assert out["english"] == "Yesterday I went to the park."
    assert "转写可能有小误差" in seen[0][0]["content"]
    assert correct.summary(out) == "go to the park → went to the park（错误）"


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
    """不打分了：没有评测接口。练这句的入口先不开放（发音交给发音页面），连读标注接口保留。"""
    monkeypatch.setattr(tts, "enabled", lambda: True)
    assert client.get("/api/status").json()["practice"] is False
    assert client.post("/api/practice/session", json={"text": "Hello there."}).status_code in (404, 405)
    flow = client.get("/api/practice/flow", params={"text": "A lot of people"}).json()
    assert [w["text"] for w in flow["words"]] == ["A", "lot", "of", "people"]


def test_demo_and_user_english_use_tts_with_real_slow_speed(monkeypatch, tmp_path):
    """2026-12-01 起示范音和用户英文版都用平常的 TTS（qwen-audio-3.1-tts-flash + Bella），慢速按慢语速重新合成；打字回答朗读不带语速。"""
    calls = []
    monkeypatch.setattr(tts, "enabled", lambda: True)
    monkeypatch.setattr(config, "TTS_MODEL", "qwen-audio-3.1-tts-flash")
    def fake(text, name=None, rate=1.0):
        calls.append((text, rate))
        (config.UPLOAD_DIR / name).parent.mkdir(parents=True, exist_ok=True)
        (config.UPLOAD_DIR / name).write_bytes(b"x")
        return name
    monkeypatch.setattr(tts, "synthesize", fake)
    demo = client.post("/api/practice/tts", json={"text": "Did you get a chance to look at it?", "rate": 0.75}).json()
    assert demo["rate_applied"] is True and demo["audio_url"].endswith(".wav")
    mine = client.post("/api/tts", json={"text": "How do I say it?", "always": True, "rate": 0.75}).json()
    assert mine["rate_applied"] is True
    reply = client.post("/api/tts", json={"text": "Sure.", "rate": 0.75}).json()
    assert reply["rate_applied"] is False
    client.post("/api/tts", json={"text": "How do I say it?", "always": True, "rate": 0.75})  # 合成过：直接用文件
    assert calls == [("Did you get a chance to look at it?", 0.75), ("How do I say it?", 0.75), ("Sure.", 1.0)]
    from app.main import _tts_cache_name
    assert _tts_cache_name("Hi.") == _tts_cache_name("Hi.", 1.0) != _tts_cache_name("Hi.", 0.75)


def test_old_tts_model_cannot_slow_down(monkeypatch):
    """qwen3-tts-* 不认语速：合成 1 倍的，rate_applied=False，由前端放慢。"""
    monkeypatch.setattr(config, "TTS_MODEL", "qwen3-tts-flash")
    assert not tts.rate_supported()
    assert "rate" not in tts._request("Hi.", 0.75)[1]["input"]
    monkeypatch.setattr(config, "TTS_MODEL", "qwen-audio-3.1-tts-flash")
    assert tts._request("Hi.", 0.75)[1]["input"]["rate"] == 0.75
