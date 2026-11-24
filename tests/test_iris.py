"""语音优先的 Iris（设计方案 v1）：一天一个会话、结束后异步整理、新分类、长期记忆、记忆模型、语音复习。演示模式。"""

import os
import tempfile
import time
from datetime import datetime, timedelta

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="english_gap_test_"))
os.environ["LLM_MODEL"] = "mock"
os.environ["ACCESS_PASSWORD"] = ""
os.environ["VOICE_MODEL"] = "mock"
os.environ["TTS_PROVIDER"] = "browser"
os.environ["LLM_EXTRA_BODY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app import config, daily, extract, llm, organize, taxonomy  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Conversation, Gap, Message  # noqa: E402

client = TestClient(app)

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _say(conv_id: int, text: str, image: bool = False):
    files = {"image": ("shot.png", PNG, "image/png")} if image else None
    r = client.post(f"/api/conversations/{conv_id}/messages", data={"text": text}, files=files)
    assert r.status_code == 200, r.text
    return r.json()


def _wait_organized(conv_id: int) -> dict:
    for _ in range(100):
        st = client.get(f"/api/conversations/{conv_id}/organize").json()
        if st["status"] != "running":
            return st
        time.sleep(0.05)
    raise AssertionError("整理一直没结束")


def _fresh_today() -> int:
    """测试之间互不影响：把今天的会话改成昨天，再取一个新的今天。"""
    with SessionLocal() as db:
        for c in db.query(Conversation).filter(Conversation.day == daily.day_key()):
            c.day = "2000-01-01"
        for m in db.query(Message).filter(Message.created_at >= daily.day_start()):  # 今天说过的话也挪走，不然会接上那段
            m.created_at = datetime(2000, 1, 1, 12)
        for c in db.query(Conversation).filter(Conversation.day.is_(None)):  # 别的测试留下的旧版对话
            c.created_at = datetime(2000, 1, 1, 12)
        db.commit()
    return client.get("/api/today").json()["id"]


# ---------- 第 1 阶段：一天一个会话、异步整理、新分类 ----------

def test_day_starts_at_4am():
    assert daily.day_key(datetime(2026, 10, 14, 3, 59)) == "2026-10-13"
    assert daily.day_key(datetime(2026, 10, 14, 4, 0)) == "2026-10-14"
    assert daily.day_title("2026-10-14") == "10月14日"


def test_today_is_one_session_per_day():
    _fresh_today()
    a = client.get("/api/today").json()
    b = client.get("/api/today").json()
    assert a["id"] == b["id"] and a["today"] and a["day"] == daily.day_key()
    assert a["title"] == daily.day_title(daily.day_key())


def test_sessions_new_rename_and_continue():
    """可以新建会话、改名；接上的是今天最近说过话的那个，或今天自己点开的那个。"""
    first = _fresh_today()
    assert client.get("/api/today").json()["id"] == first
    _say(first, "hello there")
    second = client.post("/api/sessions", json={}).json()
    assert second["id"] != first and second["title"] == f"{daily.day_title(daily.day_key())} (2)"
    assert client.post("/api/sessions", json={}).json()["id"] == second["id"]  # 还没说话的空会话不重复建
    assert client.get("/api/today").json()["id"] == first  # 新会话还没说话：没指定就还是原来那个
    assert client.get("/api/today", params={"prefer": second["id"]}).json()["id"] == second["id"]
    _say(second["id"], "let's talk about interviews")
    assert client.get("/api/today").json()["id"] == second["id"]  # 最近说过话的那个
    client.patch(f"/api/conversations/{second['id']}", json={"title": "面试准备"})
    rows = {r["conversation_id"]: r for r in client.get("/api/sessions").json()}
    assert rows[second["id"]]["named"] and rows[second["id"]]["title"] == "面试准备"
    assert not rows[first]["named"]
    assert list(rows)[0] == second["id"]  # 最近说过话的在前
    _say(first, "back to the first one")  # 以前的会话接着聊
    assert client.get("/api/sessions").json()[0]["conversation_id"] == first
    assert rows[second["id"]]["short"] == "面试准备"  # 自己起的名字就是列表里的短名


def test_short_names_for_the_history_list(monkeypatch):
    """历史列表里的短名：说了第一句起一次，聊到第 8 句再起一次；自己改过名的不动。"""
    from app import llm, main as m
    conv = _fresh_today()
    _say(conv, "how do I say 周末去爬山")
    names = iter(["“周末爬山计划”。", "周末爬山和露营"])
    real = llm.complete
    monkeypatch.setattr(llm, "complete", lambda messages, *a, **k: next(names) if "起一个短名" in messages[0]["content"] else real(messages, *a, **k))
    m._generate_short(conv)
    rows = {r["conversation_id"]: r for r in client.get("/api/sessions").json()}
    assert rows[conv]["short"] == "周末爬山计划"
    m._generate_short(conv)  # 还没聊到第 8 句：不重起
    assert client.get("/api/sessions").json()[0]["short"] == "周末爬山计划"
    for i in range(7):
        _say(conv, f"line {i}")
    m._generate_short(conv)
    assert {r["conversation_id"]: r for r in client.get("/api/sessions").json()}[conv]["short"] == "周末爬山和露营"
    client.patch(f"/api/conversations/{conv}", json={"title": "爬山"})
    m._generate_short(conv)
    assert {r["conversation_id"]: r for r in client.get("/api/sessions").json()}[conv]["short"] == "爬山"
    assert m._short_title("How to introduce your own project in a job interview today") == "How to introduce your own project in a"


def test_nightly_counts_the_day_of_the_messages():
    """以前的会话今天又接着聊：按消息那天算，今天的等今晚再整理。"""
    old = _fresh_today()
    _say(old, "ghost 是什么意思")
    with SessionLocal() as db:
        db.get(Conversation, old).day = "2000-01-02"
        db.commit()
    now = datetime.now()
    assert old not in organize.nightly(now)
    tomorrow = datetime.fromisoformat(daily.day_key(now)) + timedelta(days=1, hours=config.DAY_START_HOUR, minutes=5)
    assert old in organize.nightly(tomorrow)


def test_end_organizes_into_new_categories_then_only_new_part():
    cid = _fresh_today()
    _say(cid, "split the bill 是什么意思")
    st = client.post(f"/api/conversations/{cid}/end").json()
    assert st["status"] == "running"
    st = _wait_organized(cid)
    assert st["status"] == "" and st["pending"] == 0 and st["organized_at"]
    gaps = client.get("/api/gaps", params={"category": "表达"}).json()
    g = next(g for g in gaps if g["unit"]["display"] == "split the bill")
    assert (g["category"], g["label"], g["gap_type"]) == ("表达", "不懂", "看不懂")

    # 结束后同一天接着聊：再结束只整理新增的部分
    _say(cid, "pay separately 呢")
    assert client.get(f"/api/conversations/{cid}/organize").json()["pending"] == 2
    client.post(f"/api/conversations/{cid}/end")
    assert _wait_organized(cid)["pending"] == 0

    # 没有新内容时结束：什么也不做
    assert client.post(f"/api/conversations/{cid}/end").json()["status"] == ""


def test_nightly_organizes_past_days_but_not_today():
    """不用手动结束：过了凌晨 4 点，前一天的会话自动整理；今天的白天还在学，不动。"""
    cid = _fresh_today()
    _say(cid, "ghosted 是什么意思")
    now = datetime.now()
    assert cid not in organize.nightly(now)  # 今天的不整理
    day = datetime.fromisoformat(daily.day_key(now))
    tomorrow_4am = day + timedelta(days=1, hours=config.DAY_START_HOUR, minutes=5)
    assert cid in organize.nightly(tomorrow_4am)
    assert client.get(f"/api/conversations/{cid}/organize").json()["pending"] == 0
    assert cid not in organize.nightly(tomorrow_4am)  # 整理过的不重复
    _say(cid, "and ghosting?")
    week_later = tomorrow_4am + timedelta(days=organize.NIGHTLY_LOOKBACK_DAYS + 1)
    assert cid not in organize.nightly(week_later)  # 超过一周的不自动补


def test_calendar_marks_days_green_or_red():
    cid = _fresh_today()
    _say(cid, "swamped 是什么意思")
    cal = client.get("/api/library/calendar").json()
    today = next(d for d in cal["days"] if d["day"] == daily.day_key())
    assert today["status"] == "pending" and today["pending"] == 2  # 红色：还没整理
    client.post(f"/api/conversations/{cid}/end")
    _wait_organized(cid)
    today = next(d for d in client.get("/api/library/calendar").json()["days"] if d["day"] == daily.day_key())
    assert today["status"] == "done" and today["gaps"] >= 1  # 绿色：已入库
    days = client.get("/api/days").json()
    assert days[0]["day"] >= days[-1]["day"]  # 历史：最近的在前


def test_failed_organize_is_red_and_can_retry(monkeypatch):
    cid = _fresh_today()
    _say(cid, "hang out 是什么意思")

    def boom(db, conv, **_):
        raise llm.LLMError("模型调用失败：额度用完了")
    monkeypatch.setattr(extract, "record", boom)
    client.post(f"/api/conversations/{cid}/end")
    st = _wait_organized(cid)
    assert st["status"] == "failed" and "额度" in st["error"]
    day = next(d for d in client.get("/api/library/calendar").json()["days"] if d["day"] == daily.day_key())
    assert day["status"] == "failed"

    monkeypatch.undo()
    assert client.post(f"/api/days/{daily.day_key()}/organize").json()["started"] == 1
    assert _wait_organized(cid)["status"] == ""


def test_restart_marks_interrupted_organize_as_failed():
    cid = _fresh_today()
    with SessionLocal() as db:
        db.get(Conversation, cid).organize_status = "running"
        db.commit()
    organize.recover()
    st = client.get(f"/api/conversations/{cid}/organize").json()
    assert st["status"] == "failed" and "重启" in st["error"]


def test_text_only_organizer_reads_image_text(monkeypatch):
    """整理模型只读文字（如 DeepSeek）：图片先抄成文字，录音、图片都不附上。"""
    monkeypatch.setattr(config, "ORGANIZE_TEXT_ONLY", True)
    seen = {}
    real = llm.complete

    def spy(msgs, model=None):
        if "提炼" in str(msgs[0]["content"]):
            seen["parts"] = msgs[1]["content"]
        return real(msgs, model)
    monkeypatch.setattr(llm, "complete", spy)
    cid = _fresh_today()
    _say(cid, "图里这个词什么意思", image=True)
    organize.start(cid, wait=True)
    parts = seen["parts"]
    assert all(p["type"] == "text" for p in parts)
    assert any("图里的文字：City Opens New Library" in p["text"] for p in parts)
    with SessionLocal() as db:
        assert any(m.image_text for m in db.get(Conversation, cid).messages)


def test_taxonomy_maps_to_old_gap_types():
    assert taxonomy.gap_type_of("听力", "不懂") == "听不出"
    assert taxonomy.gap_type_of("表达", "不地道") == "不会用"
    assert taxonomy.gap_type_of("语法", "说错") == "说错写错"
    assert taxonomy.normalize({"category": "乱写", "gap_type": "分不清"}, "word") == ("单词", "分不清", "分不清")


def test_edit_category_and_label():
    cid = _fresh_today()
    _say(cid, "lowball 是什么意思")
    organize.start(cid, wait=True)
    g = next(g for g in client.get("/api/gaps").json() if g["unit"]["display"] == "lowball")
    out = client.patch(f"/api/gaps/{g['id']}", json={"category": "语用", "label": "不地道"}).json()
    assert (out["category"], out["label"], out["gap_type"]) == ("语用", "不地道", "不会用")
    with SessionLocal() as db:
        assert db.get(Gap, out["id"]).skills == ["说"]


# ---------- 第 2 阶段：长期记忆 ----------

from app import memory  # noqa: E402
from app.models import MemoryVersion  # noqa: E402


def test_agent_defaults_and_is_editable_with_versions():
    m = client.get("/api/memory").json()
    assert m["agent"].startswith("# Iris") and m["agent_default"].startswith("# Iris")
    client.put("/api/memory/agent", json={"content": "# Iris\n你叫 Iris，说话很简短。"})
    client.put("/api/memory/agent", json={"content": "# Iris\n第二版"})
    versions = client.get("/api/memory/agent/versions").json()
    assert versions[0]["content"].endswith("第二版")
    client.post(f"/api/memory/versions/{versions[1]['id']}/restore")
    assert client.get("/api/memory").json()["agent"].endswith("说话很简短。")
    assert client.put("/api/memory/nope", json={"content": "x"}).status_code == 404
    client.put("/api/memory/agent", json={"content": memory.DEFAULT_AGENT})


def test_memory_goes_into_iris_prompt(monkeypatch):
    client.put("/api/memory/profile_user", json={"content": "目标：明年出国交流"})
    seen = {}
    real = llm.stream

    def spy(msgs, model=None):
        seen["system"] = msgs[0]["content"]
        return real(msgs, model)
    monkeypatch.setattr(llm, "stream", spy)
    cid = _fresh_today()
    client.post(f"/api/conversations/{cid}/messages/stream", data={"text": "hi"})
    assert "你是 Iris" in seen["system"] and "目标：明年出国交流" in seen["system"]
    client.put("/api/memory/profile_user", json={"content": ""})


def test_profile_updated_after_organize_and_keeps_30_versions():
    cid = _fresh_today()
    _say(cid, "I go to gym yesterday")
    organize.start(cid, wait=True)
    assert "演示数据" in client.get("/api/memory").json()["profile_ai"]
    versions = client.get("/api/memory/profile_ai/versions").json()
    assert versions[0]["source"] == "ai"
    with SessionLocal() as db:
        for i in range(40):
            memory.save(db, "profile_ai", f"第 {i} 版", source="ai")
        db.commit()
        assert db.query(MemoryVersion).filter(MemoryVersion.key == "profile_ai").count() == 30


def test_long_day_is_compacted_into_a_summary(monkeypatch):
    monkeypatch.setattr(memory, "COMPACT_AT", 6)
    monkeypatch.setattr(memory, "KEEP_RECENT", 4)
    cid = _fresh_today()
    for i in range(4):
        _say(cid, f"sentence number {i}")
    memory.compact(cid)
    with SessionLocal() as db:
        conv = db.get(Conversation, cid)
        assert conv.summary and conv.summary_upto
        assert len([m for m in memory.visible_messages(conv) if m.role != "material"]) == 4
    seen = {}
    real = llm.stream

    def spy(msgs, model=None):
        seen["msgs"] = msgs
        return real(msgs, model)
    monkeypatch.setattr(llm, "stream", spy)
    client.post(f"/api/conversations/{cid}/messages/stream", data={"text": "and now?"})
    assert "今天早些时候聊过的（摘要）" in seen["msgs"][0]["content"]
    assert len(seen["msgs"]) == 1 + 4 + 1  # 系统 + 最近 4 条原话 + 这一句


# ---------- 第 3 阶段：记忆模型、专门复习、暗号 ----------

import json as _json  # noqa: E402

from app import markers, schedule  # noqa: E402
from app.models import ReviewAttempt, Unit  # noqa: E402


def _due_gap(display: str, label: str = "说不出", category: str = "表达") -> int:
    with SessionLocal() as db:
        u = Unit(unit_type="chunk", key=f"{display}-{time.time()}", display=display)
        db.add(u)
        db.flush()
        g = Gap(unit_id=u.id, gap_type=taxonomy.gap_type_of(category, label), category=category, label=label,
                recall_question=f"想说“……”，怎么说？（{display}）", answer="意思是……", status="active",
                stability=2.0, last_recall_at=datetime.now() - timedelta(days=5),
                due_at=datetime.now() - timedelta(days=1))
        db.add(g)
        db.commit()
        return g.id


def test_markers_parse_and_strip():
    text = "[复习:12] Okay, how would you say it? [播放：7] [确认结束?]"
    assert markers.parse(text) == [{"kind": "review", "gap_id": 12}, {"kind": "play", "gap_id": 7},
                                   {"kind": "confirm_end"}]
    assert markers.strip(text) == "Okay, how would you say it?"


def test_listen_markers_play_clips_and_resume():
    text = "这里是 while，读得很轻。[慢放:15.6-17.4][放：17.4 - 15.6] [继续][收起]"
    assert markers.parse(text) == [{"kind": "clip", "start": 15.6, "end": 17.4, "rate": markers.SLOW_RATE},
                                   {"kind": "clip", "start": 15.6, "end": 17.4, "rate": 1.0},
                                   {"kind": "resume"}, {"kind": "close_listen"}]
    assert markers.strip(text) == "这里是 while，读得很轻。"


def test_gap_markers_and_extra_section():
    text = "这里是故意压得很低的报价。\n例句：They made a lowball offer.\n拓展：\n- lowball sb 故意压价 [GAP:单词:lowball][GAP：表达：split the bill]"
    assert markers.gaps(text) == [{"kind": "gap", "category": "单词", "text": "lowball"},
                                  {"kind": "gap", "category": "表达", "text": "split the bill"}]
    main, extra = markers.split_extra(markers.strip(text))
    assert main.endswith("lowball offer.") and extra == "- lowball sb 故意压价"
    assert markers.split_extra("我们拓展一下：不是拓展段") == ("我们拓展一下：不是拓展段", "")
    assert markers.split_extra("主体\n**拓展**：搭配")[1] == "搭配"


def test_voice_reply_does_not_read_the_extra_section(monkeypatch):
    real = llm.stream

    def fake(msgs, model=None):
        if "转写" in str(msgs[0]["content"]):
            return real(msgs, model)
        return iter(["这里是故意压得很低的报价，比如 a lowball offer。\n拓展：", "\n- lowball sb 故意压价\n", "[GAP:单词:lowball]"])
    monkeypatch.setattr(llm, "stream", fake)
    cid = _fresh_today()
    ev = _events(client.post(f"/api/conversations/{cid}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")}))
    spoken = " ".join(e["text"] for e in ev if e["type"] == "sentence")
    assert "lowball offer" in spoken and "拓展" not in spoken and "故意压价" not in spoken
    assert any(e["type"] == "extra" and "故意压价" in e["text"] for e in ev)
    assert {"type": "marker", "kind": "gap", "category": "单词", "text": "lowball"} in ev
    done = next(e for e in ev if e["type"] == "done")
    assert "故意压价" in done["assistant"]["text"] and "[GAP" not in done["assistant"]["text"]


def _system_prompt(monkeypatch, cid: int, text: str) -> str:
    seen = {}
    real = llm.stream

    def spy(msgs, model=None):
        seen["system"] = msgs[0]["content"]
        return real(msgs, model)
    monkeypatch.setattr(llm, "stream", spy)
    client.post(f"/api/conversations/{cid}/messages/stream", data={"text": text})
    monkeypatch.undo()
    return seen["system"]


def test_drill_list_shows_answers_only_when_reviewing(monkeypatch):
    gid = _due_gap("cut corners")
    cid = _fresh_today()
    plain = _system_prompt(monkeypatch, cid, "I had a long day")
    assert f"编号 {gid}" in plain and "答案：" not in plain
    asked = _system_prompt(monkeypatch, cid, "考考我")
    assert f"编号 {gid}" in asked and "答案：cut corners" in asked and "正在专门复习" in asked


def _wav16k(samples: bytes) -> bytes:
    return (
        b"RIFF" + (36 + len(samples)).to_bytes(4, "little") + b"WAVEfmt " + (16).to_bytes(4, "little")
        + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (16000).to_bytes(4, "little")
        + (32000).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
        + b"data" + len(samples).to_bytes(4, "little") + samples
    )


WAV = _wav16k(b"".join((3000 if (i // 36) % 2 else -3000).to_bytes(2, "little", signed=True) for i in range(8000)))


def _events(resp) -> list[dict]:
    return [_json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_voice_reply_markers_are_not_spoken(monkeypatch):
    gid = _due_gap("call it a day")
    real = llm.stream

    def fake(msgs, model=None):
        if "转写" in str(msgs[0]["content"]):
            return real(msgs, model)
        return iter([f"[复习:{gid}] How would you", " say it? Try it."])
    monkeypatch.setattr(llm, "stream", fake)
    cid = _fresh_today()
    ev = _events(client.post(f"/api/conversations/{cid}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")}))
    assert {"type": "marker", "kind": "review", "gap_id": gid} in ev
    sentences = [e["text"] for e in ev if e["type"] == "sentence"]
    assert sentences and not any("[" in t for t in sentences)
    done = next(e for e in ev if e["type"] == "done")
    assert done["assistant"]["text"].startswith("How would you") and done["assistant"]["markers"][0]["gap_id"] == gid
    with SessionLocal() as db:  # 存的是带暗号的原文：整理时据此知道这是专门复习
        assert db.get(Message, done["assistant"]["id"]).text.startswith(f"[复习:{gid}]")


def test_voice_play_marker_follows_previous_pcm_and_precedes_next(monkeypatch):
    from app import tts
    monkeypatch.setattr(tts, "enabled", lambda: True)
    monkeypatch.setattr(tts, "stream_pcm", lambda text: iter([b"\x01\x00"]))
    monkeypatch.setattr(llm, "stream", lambda *args: iter(["Listen first. [播放:7] Tell me what you heard."]))
    cid = _fresh_today()
    ev = _events(client.post(f"/api/conversations/{cid}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")}))
    audio = [e["type"] for e in ev if e["type"] == "pcm" or e.get("kind") == "play"]
    assert audio == ["pcm", "marker", "pcm"]
    assert next(e for e in ev if e.get("kind") == "play")["ordered"] is True


def test_voice_empty_tts_is_reported_and_later_sentence_survives(monkeypatch):
    from app import tts
    monkeypatch.setattr(tts, "enabled", lambda: True)
    monkeypatch.setattr(tts, "stream_pcm", lambda text: iter([] if "First" in text else [b"\x01\x00"]))
    monkeypatch.setattr(llm, "stream", lambda *args: iter(["First sentence. Second sentence."]))
    cid = _fresh_today()
    ev = _events(client.post(f"/api/conversations/{cid}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")}))
    assert any(e["type"] == "audio_fail" and e["index"] == 0 for e in ev)
    assert any(e["type"] == "pcm" and e["index"] == 1 for e in ev)
    assert any(e["type"] == "done" for e in ev)


def test_drill_answers_are_judged_when_organizing():
    gid = _due_gap("hit the road")
    cid = _fresh_today()
    with SessionLocal() as db:
        db.add_all([
            Message(conversation_id=cid, role="user", text="考考我"),
            Message(conversation_id=cid, role="assistant", text=f"[复习:{gid}] 想说“我们该走了”，怎么说？"),
            Message(conversation_id=cid, role="user", text="Let's hit the road."),
            Message(conversation_id=cid, role="assistant", text="Exactly!"),
        ])
        db.commit()
        before = db.get(Gap, gid).stability
    organize.start(cid, wait=True)
    with SessionLocal() as db:
        g = db.get(Gap, gid)
        attempt = db.query(ReviewAttempt).filter(ReviewAttempt.gap_id == gid).one()
        assert (attempt.mode, attempt.verdict) == ("drill", "pass")
        assert g.stability > before and g.due_at > datetime.now() and g.review_count == 1


def test_review_card_hides_the_answer_in_the_clue():
    gid = _due_gap("split the bill")
    card = client.get(f"/api/gaps/{gid}/card").json()
    assert "split the bill" not in card["clue"] and card["unit"] == "split the bill"
    assert (card["category"], card["label"]) == ("表达", "说不出")


# ---------- 第 5 阶段：导出 Excel，每个类别一张表 ----------

def test_excel_has_one_sheet_per_category():
    from io import BytesIO

    from openpyxl import load_workbook
    cid = _fresh_today()
    _say(cid, "hang loose 是什么意思")
    organize.start(cid, wait=True)
    _due_gap("hit the sack")
    r = client.get("/api/export", params={"format": "xlsx"})
    assert r.status_code == 200
    wb = load_workbook(BytesIO(r.content))
    assert wb.sheetnames == list(taxonomy.CATEGORIES)
    rows = [[c.value for c in row] for row in wb["表达"].iter_rows()]
    assert rows[0][:3] == ["表达", "想表达的意思", "我当时的说法"]
    assert any(row[0] == "hang loose" for row in rows[1:])
    only = load_workbook(BytesIO(client.get("/api/export", params={"format": "xlsx", "category": "语法"}).content))
    assert only["表达"].max_row == 1  # 只导出语法：其他表只有表头


# ---------- 开屏：最近整理的 GAP 摘要，点一下 Iris 就问它 ----------

def test_home_recall_lists_recent_gaps_briefly():
    cid = _fresh_today()
    _say(cid, "break the ice 是什么意思")
    organize.start(cid, wait=True)
    items = client.get("/api/home/recall").json()
    assert any(i["text"].startswith("break the ice") for i in items)
    assert all(len(i["text"]) <= 25 for i in items)  # 只漂关键词


def test_recall_keywords_are_clipped_between_words():
    from app.main import _clip_words
    assert _clip_words("break the ice") == "break the ice"
    assert _clip_words("I was wondering if you could help me with this") == "I was wondering if you…"
    long = "间接疑问句要用陈述句语序，比如问别人某句话用英语怎么说的时候"
    assert len(long) > 24 and _clip_words(long) == long[:24].rstrip("，") + "…"


def test_tapping_a_recall_makes_iris_greet_and_ask_it(monkeypatch):
    gid = _due_gap("call it a night")
    seen = {}
    real = llm.stream

    def spy(msgs, model=None):
        seen["last"] = msgs[-1]["content"]
        return real(msgs, model)
    monkeypatch.setattr(llm, "stream", spy)
    cid = _fresh_today()
    ev = _events(client.post(f"/api/conversations/{cid}/opener", json={"gap_id": gid}))
    assert f"编号 {gid}" in seen["last"] and f"[复习:{gid}]" in seen["last"]
    assert any(e["type"] == "sentence" for e in ev) and ev[-1]["type"] == "done"
    with SessionLocal() as db:  # 请求那句不存，Iris 的回答存进今天的会话
        roles = [m.role for m in db.get(Conversation, cid).messages]
        assert roles == ["assistant"]


def test_welcome_back_only_after_a_while_and_once():
    cid = _fresh_today()
    assert client.post("/api/today/welcome").json()["message"] is None  # 今天还没聊过：不打招呼
    with SessionLocal() as db:
        db.add_all([Message(conversation_id=cid, role="user", text="how do I say AA"),
                    Message(conversation_id=cid, role="assistant", text="[GAP:表达:split the bill] Let's split the bill.")])
        db.commit()
    assert client.post("/api/today/welcome").json()["message"] is None  # 刚聊完：不打
    with SessionLocal() as db:
        for m in db.query(Message).filter(Message.conversation_id == cid):
            m.created_at = datetime.now() - timedelta(minutes=30)
        db.commit()
    assert client.post("/api/today/welcome").json()["message"] is None  # 才离开半小时：不打
    with SessionLocal() as db:
        for m in db.query(Message).filter(Message.conversation_id == cid):
            m.created_at = datetime.now() - timedelta(hours=2)
        db.commit()
    msg = client.post("/api/today/welcome").json()["message"]
    assert msg and msg["kind"] == "welcome" and msg["role"] == "assistant" and msg["text"]
    assert client.post("/api/today/welcome").json()["message"] is None  # 上一句已经是招呼：不再打
    assert client.get("/api/today").json()["messages"][-1]["kind"] == "welcome"


def test_voice_question_can_carry_screenshots(monkeypatch):
    """通话中点 ＋ 挂上的截图，跟说的下一句话一起发：模型看得到图，消息里存着图。"""
    seen = {}
    real = llm.stream

    def spy(msgs, model=None):
        if "转写" not in str(msgs[0]["content"]):
            seen["last"] = msgs[-1]["content"]
        return real(msgs, model)
    monkeypatch.setattr(llm, "stream", spy)
    cid = _fresh_today()
    files = [("audio", ("a.wav", WAV, "audio/wav")), ("images", ("a.png", PNG, "image/png")), ("images", ("b.png", PNG, "image/png"))]
    ev = _events(client.post(f"/api/conversations/{cid}/voice/stream", files=files))
    done = next(e for e in ev if e["type"] == "done")
    assert len(done["user"]["image_urls"]) == 2
    assert sum(1 for p in seen["last"] if p.get("type") == "image_url") == 2


def test_listen_window_markers():
    assert markers.parse("好，先收起来，待会儿接着听。[收起视频]") == [{"kind": "listen_mini"}]
    assert markers.parse("好，打开了。[打开视频:12]") == [{"kind": "listen_open", "material_id": 12}]
    assert markers.parse("[打开视频]") == [{"kind": "listen_open", "material_id": None}]
    assert markers.strip("先收起来 [收起视频]") == "先收起来"


def test_listen_fixup_adds_missing_markers_and_words():
    from app.main import _listen_fixup
    # 说了“先收起来”，Iris 忘了写暗号：补上
    assert _listen_fixup("先收起来，我问个别的", "好，先收起来。你想问什么？", ("open", 1)).endswith("[收起视频]")
    # 视频窗没开着：不补
    assert "[收起视频]" not in _listen_fixup("先收起来", "好。", None)
    # 只写了暗号：补一句话
    assert markers.strip(_listen_fixup("接着听吧", "[打开视频:1]", ("mini", 1))) == "好，接着听。"
    # 正常的回复不动
    assert _listen_fixup("this 怎么读", "读 /ðɪs/。", ("open", 1)) == "读 /ðɪs/。"


def test_long_day_is_organized_in_chunks_with_live_tags_as_checklist(monkeypatch):
    """一天几十轮一次交给模型会漏记（10 月 17 日：50 个当场标记，0 个新 GAP）：分段整理，当场标的学习点逐条列给模型。"""
    cid = _fresh_today()
    with SessionLocal() as db:
        for i in range(30):
            db.add_all([Message(conversation_id=cid, role="user", text=f"word{i} 是什么意思"),
                        Message(conversation_id=cid, role="assistant", text=f"[GAP:单词:word{i}] word{i} 的意思是……")])
        db.commit()
    prompts = []
    real = llm.complete

    def spy(msgs, model=None):
        if "提炼" in str(msgs[0]["content"]):
            prompts.append(str(msgs[1]["content"]))
        return real(msgs, model)
    monkeypatch.setattr(llm, "complete", spy)
    organize.start(cid, wait=True)
    assert len(prompts) >= 3  # 60 条消息分成几段
    assert all("Iris 当场标出的候选" in p for p in prompts)
    assert "word0" in prompts[0] and "word29" in prompts[-1] and "word29" not in prompts[0]
    with SessionLocal() as db:
        assert extract.pending_count(db.get(Conversation, cid)) == 0


def test_added_markers_keeps_prepended_video_action():
    from app import markers
    before = "[GAP:听力:长句] 好，打开了。"
    after = "[打开视频:42] " + before
    assert markers.added(before, after) == [{"kind": "listen_open", "material_id": 42}]
    assert markers.added("[继续]", "[继续][继续]") == [{"kind": "resume"}]
    assert markers.added("[继续][收起视频]", "[收起视频][继续]") == []


def test_continue_talking_about_a_gap():
    """GAP 库「继续聊」：新会话以这个 GAP 命名，Iris 整段都知道它和原对话附近的几句，先开口。"""
    cid = _fresh_today()
    _say(cid, "split the bill 是什么意思")
    client.post(f"/api/conversations/{cid}/end")
    _wait_organized(cid)
    g = next(g for g in client.get("/api/gaps").json() if g["unit"]["display"] == "split the bill")
    conv = client.post(f"/api/gaps/{g['id']}/discuss").json()
    again = client.post(f"/api/gaps/{g['id']}/discuss").json()
    assert conv["id"] != again["id"] and conv["id"] != cid  # 每次都开新的
    assert conv["title"] == (g["card"]["title"] or "split the bill") and conv["day"] == daily.day_key()
    from app.main import _chat_history
    with SessionLocal() as db:
        system = _chat_history(db.get(Conversation, conv["id"]))[0]["content"]
    assert "继续聊" in system and "学习者：split the bill 是什么意思" in system
    r = client.post(f"/api/conversations/{conv['id']}/opener", json={"discuss": True})
    assert r.status_code == 200 and '"done"' in r.text
    msgs = client.get(f"/api/conversations/{conv['id']}").json()["messages"]
    assert [m["role"] for m in msgs] == ["assistant"]  # 开场请求不存，Iris 的话存
    # 晚上整理：这段会话标上是围绕哪张卡聊的
    import importlib.util, sys
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("gap_episodes", Path(config.BASE_DIR) / "scripts" / "night_gap" / "gap_episodes.py")
    mod = importlib.util.module_from_spec(spec); sys.modules["gap_episodes"] = mod; spec.loader.exec_module(mod)
    _say(conv["id"], "so I can say let's split it?")
    transcript, _ = mod.load_day(config.DATA_DIR, daily.day_key())
    assert any(m.get("topic", "").endswith(conv["title"]) for m in transcript)
