"""纠错和英文版的规则：中文不划掉；有中文一定给出英文版；模型偶尔出错时再试一次。"""
import json

from app import correct, llm


def _replies(monkeypatch, *outputs):
    calls = []

    def fake(messages, model=None):
        calls.append(messages)
        out = outputs[min(len(calls), len(outputs)) - 1]
        if isinstance(out, Exception):
            raise out
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)

    monkeypatch.setattr(llm, "complete", fake)
    return calls


def test_pure_english_marks_errors_in_place(monkeypatch):
    _replies(monkeypatch, {"edits": [{"type": "error", "original": "a apple", "replacement": "an apple"}],
                           "english": "I ate an apple."})
    out = correct.check("I ate a apple.")
    assert [(e["original"], e["replacement"]) for e in out["edits"]] == [("a apple", "an apple")]


def test_mixed_message_keeps_chinese_and_corrects_only_english(monkeypatch):
    text = "我昨天 go to the park 了，很开心"
    _replies(monkeypatch, {"edits": [
        {"type": "error", "original": "go to", "replacement": "went to"},
        {"type": "zh", "original": "很开心", "replacement": "it was fun"},
        {"type": "error", "original": "我昨天", "replacement": "Yesterday I"},
    ], "english": "Yesterday I went to the park, and it was fun."})
    out = correct.check(text, spoken=True)
    assert [e["original"] for e in out["edits"]] == ["go to"]
    assert out["english"] == "Yesterday I went to the park, and it was fun."


def test_chinese_message_always_gets_english_retrying_once(monkeypatch):
    calls = _replies(monkeypatch, {"edits": [], "english": ""}, {"edits": [], "english": "How's the project going?"})
    out = correct.check("项目进度怎么样了")
    assert len(calls) == 2 and out["english"] == "How's the project going?"


def test_broken_json_or_failed_call_is_retried(monkeypatch):
    calls = _replies(monkeypatch, "not json", {"edits": [], "english": "OK."})
    assert correct.check("好的")["english"] == "OK." and len(calls) == 2
    calls = _replies(monkeypatch, llm.LLMError("timeout"), {"edits": [], "english": "Hi."})
    assert correct.check("你好")["english"] == "Hi." and len(calls) == 2


def test_gives_up_after_two_failures(monkeypatch):
    calls = _replies(monkeypatch, llm.LLMError("down"))
    assert correct.check("你好") is None and len(calls) == 2


def test_english_with_chinese_characters_is_not_shown(monkeypatch):
    _replies(monkeypatch, {"edits": [], "english": "I like 火锅"})
    out = correct.check("我喜欢火锅")
    assert "english" not in out
