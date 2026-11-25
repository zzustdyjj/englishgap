"""端到端流程测试（演示模式，不调用真实模型）：截图提问 → 记录 → 列表 → 复习 → 导出。"""

import uuid
import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="english_gap_test_")
os.environ["LLM_MODEL"] = "mock"
# 不受本机 .env 影响
os.environ["ACCESS_PASSWORD"] = ""
os.environ["VOICE_MODEL"] = "mock"
os.environ["TTS_PROVIDER"] = "browser"
os.environ["LLM_EXTRA_BODY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)

# 1x1 PNG
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _wav16k(samples: bytes) -> bytes:
    return (
        b"RIFF" + (36 + len(samples)).to_bytes(4, "little") + b"WAVEfmt " + (16).to_bytes(4, "little")
        + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (16000).to_bytes(4, "little")
        + (32000).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
        + b"data" + len(samples).to_bytes(4, "little") + samples
    )


# 0.5 秒“有人说话”的录音（音量像说话的 220Hz 方波）和 0.5 秒纯静音
WAV = _wav16k(b"".join((3000 if (i // 36) % 2 else -3000).to_bytes(2, "little", signed=True) for i in range(8000)))
SILENT_WAV = _wav16k(b"\x00" * 16000)


def new_conv(source: str | None = None) -> int:
    body = {"json": {"source": source}} if source else {}
    return client.post("/api/conversations", **body).json()["id"]


def ask(conv_id: int, text: str, image: bool = False):
    files = {"image": ("shot.png", PNG, "image/png")} if image else None
    return client.post(f"/api/conversations/{conv_id}/messages", data={"text": text}, files=files)


def test_full_flow():
    cid = new_conv()
    r = ask(cid, "Normal University 里的 normal 是什么意思？", image=True)
    assert r.status_code == 200
    assert r.json()["user"]["image_url"].startswith("/uploads/")

    r = client.post(f"/api/conversations/{cid}/record")
    assert r.status_code == 200
    gaps = r.json()["gaps"]
    assert len(gaps) == 1 and gaps[0]["is_new"]
    gap_id = gaps[0]["gap_id"]

    # 没有新消息时不能重复记录
    assert client.post(f"/api/conversations/{cid}/record").status_code == 400

    listed = client.get("/api/gaps").json()
    gap = next(g for g in listed if g["id"] == gap_id)
    assert gap["encounters"][0]["image_url"].startswith("/uploads/")
    assert gap["status"] == "active" and gap["recall_question"]  # 强证据直接进入学习中

    # 复习：已解决后不再出现在队列中（新记下的要过两天才第一次复习，这里提前取）
    assert client.get("/api/review/next", params={"ahead": "true"}).json()["gap"] is not None
    assert client.patch(f"/api/gaps/{gap_id}", json={"status": "solved"}).status_code == 200
    ids = [g["id"] for g in client.get("/api/gaps", params={"status": "active"}).json()]
    assert gap_id not in ids

    for t in client.get("/api/templates").json():
        r = client.get("/api/export", params={"template": t["id"]})
        assert r.status_code == 200
        if any(b["source"] == "images" for b in t["spec"]["blocks"]):
            assert "data:image/png;base64," in r.text


def test_same_unit_merges_and_reactivates():
    cid = new_conv()
    ask(cid, "split the bill 是什么意思")
    first = client.post(f"/api/conversations/{cid}/record").json()["gaps"][0]
    client.patch(f"/api/gaps/{first['gap_id']}", json={"status": "solved"})

    cid2 = new_conv()
    ask(cid2, "Split the bill 和 pay separately 有什么区别")
    second = client.post(f"/api/conversations/{cid2}/record").json()["gaps"][0]

    assert second["gap_id"] == first["gap_id"] and not second["is_new"]
    gap = next(g for g in client.get("/api/gaps").json() if g["id"] == first["gap_id"])
    assert gap["status"] == "active"
    assert len(gap["encounters"]) == 2


def test_access_password(monkeypatch):
    from app import config

    monkeypatch.setattr(config, "ACCESS_PASSWORD", "secret-pass")
    c = TestClient(app)
    assert c.get("/api/gaps").status_code == 401
    assert c.get("/", follow_redirects=False).headers["location"] == "/login"
    assert c.get("/static/app.js").status_code == 200

    r = c.post("/login", data={"password": "wrong"}, follow_redirects=False)
    assert "error" in r.headers["location"]
    assert c.get("/api/gaps").status_code == 401

    c.post("/login", data={"password": "secret-pass"}, follow_redirects=False)
    assert c.get("/api/gaps").status_code == 200


def test_rejects_empty_message():
    cid = new_conv()
    assert ask(cid, "  ").status_code == 400


def test_text_mode():
    cid = new_conv("text")  # 旧版的模式名照样能建，统一成 chat
    conv = client.get(f"/api/conversations/{cid}").json()
    assert conv["source"] == "chat" and conv["title"] == "新对话"
    assert ask(cid, "I want split the bill").status_code == 200
    assert client.get(f"/api/conversations/{cid}").json()["title"] == "I want split the bill"


def test_voice_flow():
    cid = new_conv("voice")
    r = client.post(f"/api/conversations/{cid}/voice", files={"audio": ("s.wav", WAV, "audio/wav")})
    assert r.status_code == 200, r.text
    user, ai = r.json()["user"], r.json()["assistant"]
    assert user["audio_url"].startswith("/uploads/") and user["text"]  # 原声 + 转写
    assert ai["text"] and ai["audio_url"] is None  # 演示模式不合成语音，由前端朗读

    # 不是 WAV 的录音被拒绝
    bad = client.post(f"/api/conversations/{cid}/voice", files={"audio": ("s.wav", b"nope", "audio/wav")})
    assert bad.status_code == 400

    gaps = client.post(f"/api/conversations/{cid}/record").json()["gaps"]
    assert gaps


def test_export_groups_by_skill():
    html = client.get("/api/export", params={"template": "by_skill"}).text
    assert "口语表达" in html  # 新分类下，非听力的 GAP 都算口语


def test_delete_conversation_keeps_gaps():
    cid = new_conv()
    ask(cid, "separately 是什么意思")
    gap_id = client.post(f"/api/conversations/{cid}/record").json()["gaps"][0]["gap_id"]
    assert client.delete(f"/api/conversations/{cid}").status_code == 200
    assert client.get(f"/api/conversations/{cid}").status_code == 404
    assert any(g["id"] == gap_id for g in client.get("/api/gaps").json())


# ---------- 三层模型：直接测试入库规则（不经过模型） ----------

from app import extract  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Conversation, RecordBatch  # noqa: E402


def _apply(items: list[dict]) -> tuple[list[dict], int]:
    """在一个新对话里入库给定条目，返回结果和对话 id。"""
    with SessionLocal() as db:
        conv = Conversation(source="text", title="t")
        db.add(conv)
        db.flush()
        batch = RecordBatch(conversation_id=conv.id)
        db.add(batch)
        db.flush()
        results = extract.apply_items(db, conv, batch, items, [], {}, {})
        db.commit()
        return results, conv.id


def _item(key, gap_type="看不懂", strength="strong", unit_type="chunk", attempts=None, sense=None, skills=("读",)):
    return {
        "unit": {"type": unit_type, "key": key, "display": key.split("#")[0], "sense": sense},
        "gap_type": gap_type,
        "skills": list(skills),
        "evidence": {"strength": strength, "kind": "测试"},
        "recall_question": f"{key}?",
        "answer": "a",
        "encounter": {"scene": "s", "question": "q", "attempts": attempts or []},
    }


def test_weak_evidence_observes_then_upgrades_across_conversations():
    r1, _ = _apply([_item("hang out", strength="weak")])
    assert r1[0]["status"] == "observing"
    # 同一个对话里再出现不升级：需要不同的对话
    r2, _ = _apply([_item("hang out", strength="weak")])
    assert r2[0]["gap_id"] == r1[0]["gap_id"]
    assert r2[0]["status"] == "active" and r2[0]["upgraded"]


def test_strong_evidence_goes_straight_to_learning():
    r, _ = _apply([_item("call it a day", strength="strong")])
    assert r[0]["status"] == "active" and r[0]["is_new"]


def test_same_unit_different_gap_types():
    a, _ = _apply([_item("figure out", gap_type="看不懂")])
    b, _ = _apply([_item("figure out", gap_type="不会用", skills=("说",))])
    assert a[0]["gap_id"] != b[0]["gap_id"]
    gaps = {g["id"]: g for g in client.get("/api/gaps", params={"status": ""}).json()}
    assert gaps[a[0]["gap_id"]]["unit"]["id"] == gaps[b[0]["gap_id"]]["unit"]["id"]


def test_word_senses_are_separate_units():
    a, _ = _apply([_item("normal#师范", unit_type="word", sense="师范")])
    b, _ = _apply([_item("normal#正常", unit_type="word", sense="正常")])
    gaps = {g["id"]: g for g in client.get("/api/gaps", params={"status": ""}).json()}
    ua, ub = gaps[a[0]["gap_id"]]["unit"], gaps[b[0]["gap_id"]]["unit"]
    assert ua["id"] != ub["id"]
    assert ub["possible_dup_of"] is None  # 不同义项不算重复


def test_practice_errors_leave_grammar_observations():
    attempts = [
        {"text": "I want tell you", "errors": [{"point": "动词+to do", "note": "want tell → want to tell"}]},
        {"text": "something funny that happens", "errors": [{"point": "时态-叙述过去用过去式", "note": "happens → happened"}]},
    ]
    item = _item("I want to tell you something funny that happened today", gap_type="不会用",
                 unit_type="expression", attempts=attempts, skills=("说",))
    results, _ = _apply([item])
    by_unit = {r["unit"]: r for r in results}
    assert by_unit["I want to tell you something funny that happened today"]["status"] == "active"
    # 每类错误只留观察，不拆成独立的学习中 GAP
    assert by_unit["动词+to do"]["status"] == "observing"
    assert by_unit["时态-叙述过去用过去式"]["status"] == "observing"

    # 另一个对话里同类错误再次出现 → 升级
    again, _ = _apply([_item("动词+to do", gap_type="说错写错", strength="weak", unit_type="grammar", skills=("说",))])
    assert again[0]["gap_id"] == by_unit["动词+to do"]["gap_id"]
    assert again[0]["status"] == "active"


def test_grammar_points_outside_list_become_other():
    r, _ = _apply([_item("奇怪的点", gap_type="说错写错", unit_type="grammar")])
    gap = next(g for g in client.get("/api/gaps", params={"status": ""}).json() if g["id"] == r[0]["gap_id"])
    assert gap["unit"]["key"] == "语法:其他:奇怪的点"


def test_similar_unit_flagged_as_possible_duplicate():
    first, _ = _apply([_item("take it easy")])
    with SessionLocal() as db:
        conv = Conversation(source="text", title="t")
        db.add(conv)
        db.flush()
        batch = RecordBatch(conversation_id=conv.id)
        db.add(batch)
        db.flush()
        cands = extract.candidate_units(db, "take things easy")
        r = extract.apply_items(db, conv, batch, [_item("take it easyy")], cands, {}, {})
        db.commit()
    gap = next(g for g in client.get("/api/gaps", params={"status": ""}).json() if g["id"] == r[0]["gap_id"])
    assert gap["unit"]["possible_dup_of"] is not None


def test_migrates_legacy_schema(tmp_path):
    """旧结构（gaps + occurrences）迁移到三层结构，数据不丢。"""
    from sqlalchemy import create_engine

    from app import migrate
    from app.db import Base

    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.exec_driver_sql("CREATE TABLE conversations (id INTEGER PRIMARY KEY, title TEXT, source TEXT, created_at TEXT)")
        c.exec_driver_sql("CREATE TABLE record_batches (id INTEGER PRIMARY KEY, conversation_id INT, created_at TEXT)")
        c.exec_driver_sql("CREATE TABLE gaps (id INTEGER PRIMARY KEY, anchor_text TEXT, norm_key TEXT, kind TEXT, skills TEXT,"
                          " core_note TEXT, status TEXT, created_at TEXT, updated_at TEXT, last_reviewed_at TEXT, review_count INT)")
        c.exec_driver_sql("CREATE INDEX ix_gaps_norm_key ON gaps (norm_key)")
        c.exec_driver_sql("CREATE TABLE occurrences (id INTEGER PRIMARY KEY, gap_id INT, conversation_id INT, record_batch_id INT,"
                          " scene TEXT, question TEXT, user_attempt TEXT, error TEXT, clarified TEXT, evidence TEXT,"
                          " image_path TEXT, audio_path TEXT, created_at TEXT)")
        c.exec_driver_sql("CREATE TABLE review_events (id INTEGER PRIMARY KEY, gap_id INT, result TEXT, created_at TEXT)")
        c.exec_driver_sql("INSERT INTO gaps VALUES (7, 'went', 'went', '语法', '[\"说\"]', '过去式', 'active',"
                          " '2026-10-10 10:00:00', '2026-10-10 10:00:00', NULL, 1)")
        c.exec_driver_sql("INSERT INTO occurrences VALUES (1, 7, 1, 1, '餐厅', '', 'I go', '时态', '用 went', '已解释',"
                          " NULL, 'a.wav', '2026-10-10 10:00:00')")
        c.exec_driver_sql("INSERT INTO review_events VALUES (1, 7, 'forgot', '2026-10-10 11:00:00')")
        assert migrate.needs_migration(c)
        migrate.rename_legacy(c)
    Base.metadata.create_all(eng)
    with eng.begin() as c:
        migrate.copy_legacy(c)
        gap = c.exec_driver_sql("SELECT id, gap_type, status, answer FROM gaps").one()
        enc = c.exec_driver_sql("SELECT attempts, audio_path FROM encounters").one()
        assert tuple(gap) == (7, "说错写错", "active", "过去式")
        assert "I go" in enc[0] and enc[1] == "a.wav"
        assert tuple(c.exec_driver_sql("SELECT gap_id, mode, verdict FROM review_attempts").one()) == (7, "self", "fail")
        assert c.exec_driver_sql("SELECT key FROM units").scalar() == "went"


def test_normalize_grammar_point_tolerates_copied_hints():
    from app.grammar_points import normalize_point

    assert normalize_point("动词+to do（want/need 等后面接动词要加 to）") == "动词+to do"
    assert normalize_point("其他:时态-叙述过去用过去式（yesterday…）") == "时态-叙述过去用过去式"
    assert normalize_point("语法:介词-时间(in/on/at)") == "介词-时间(in/on/at)"
    assert normalize_point("奇怪的点") == "其他:奇怪的点"


def test_only_words_keep_sense_in_key():
    assert extract.unit_key("word", "Normal#师范") == "normal#师范"
    assert extract.unit_key("chunk", "single out#单独挑出") == "single out"
    assert extract.unit_key("grammar", "动词+to do") == "语法:动词+to do"


# ---------- 模块 2：复习闭环 ----------

from datetime import date, datetime, timedelta  # noqa: E402

from app import daily, schedule  # noqa: E402


class _G:
    """只带复习字段的假 GAP，用来单独测记忆模型。"""

    def __init__(self, category="表达", encounters=()):
        self.status, self.step, self.streak, self.due_at, self.last_reviewed_at = "active", 0, 0, None, None
        self.stability, self.difficulty, self.lapses, self.used_days, self.last_recall_at = None, 5.0, 0, [], None
        self.encounters, self.category, self.created_at, self.id = list(encounters), category, datetime.now(), id(self)


class _E:
    def __init__(self, strength="strong", level="已解释"):
        self.strength, self.level = strength, level


def _days_until(dt):
    return (dt.date() - date.today()).days


def test_first_review_depends_on_how_it_was_learned():
    practiced, asked, weak = _G(encounters=[_E("strong", "独立说出")]), _G(encounters=[_E()]), _G(encounters=[_E("weak")])
    for g in (practiced, asked, weak):
        schedule.reset(g)
    assert (practiced.stability, asked.stability, weak.stability) == (4.0, 2.0, 1.0)
    assert _days_until(practiced.due_at) == 4 and not schedule.is_due(practiced)


def test_stability_grows_by_recall_quality():
    # 固定在中午：下面“同一天再 +2 小时”不能跨过午夜（晚上 10 点后跑会失败）
    day1 = (datetime.now() + timedelta(days=3)).replace(hour=12, minute=0, second=0, microsecond=0)
    out = {}
    for kind in ("spontaneous", "pass", "hinted", "fail"):
        g = _G(encounters=[_E()])
        schedule.reset(g)
        schedule.event(g, kind, now=day1)
        out[kind] = g
    s = {k: g.stability for k, g in out.items()}
    assert s["spontaneous"] > s["pass"] > s["hinted"] > 2.0 > s["fail"]
    assert out["fail"].lapses == 1 and out["fail"].difficulty == 6.0 and out["fail"].streak == 0
    # 同一天里再想起来：只涨一点点
    g = out["pass"]
    before = g.stability
    schedule.event(g, "pass", now=day1 + timedelta(hours=2))
    assert before < g.stability < before * 1.4


def test_day_starts_at_4am_for_reviews():
    """半夜 1 点算前一天：晚上 11 点复习过，1 点再想起来还是“同一天”，只涨一点点。"""
    night = (datetime.now() + timedelta(days=3)).replace(hour=23, minute=0, second=0, microsecond=0)
    g = _G(encounters=[_E()])
    schedule.reset(g)
    schedule.event(g, "spontaneous", now=night)
    before = g.stability
    schedule.event(g, "pass", now=night + timedelta(hours=2))
    assert before < g.stability < before * 1.4
    assert g.used_days == [night.date().isoformat()]
    g.due_at = night  # 已到期，但当天（4 点前）复习过的不再挑
    assert schedule.pick([g], now=night + timedelta(hours=3)) == []


def test_solved_after_using_it_on_two_days_or_long_stability():
    g = _G(encounters=[_E()])
    schedule.reset(g)
    schedule.event(g, "spontaneous", now=datetime.now() + timedelta(days=2))
    assert g.status == "active"
    schedule.event(g, "spontaneous", now=datetime.now() + timedelta(days=9))
    assert g.status == "solved" and len(g.used_days) == 2

    g = _G(encounters=[_E()])
    schedule.reset(g)
    when = datetime.now()
    while g.status == "active":
        when = g.due_at
        schedule.event(g, "pass", now=when)
    assert g.stability >= schedule.SOLVED_STABILITY


def test_pick_most_urgent_and_interleaves_categories():
    now = datetime.now()
    gaps = []
    for i, cat in enumerate(["单词", "单词", "单词", "语法", "表达"]):
        g = _G(category=cat, encounters=[_E()])
        g.stability, g.last_recall_at = 2.0, now - timedelta(days=10 - i)  # 越早越急
        g.due_at = now - timedelta(hours=1)
        gaps.append(g)
    reviewed = _G(category="语法", encounters=[_E()])
    reviewed.due_at, reviewed.last_reviewed_at = now - timedelta(hours=1), now
    picked = schedule.pick(gaps + [reviewed], now=now, limit=4)
    assert reviewed not in picked
    assert [g.category for g in picked][:3] == ["单词", "语法", "表达"]  # 每类各一条，按急迫程度
    assert picked[3] is gaps[1]


def _active_gap(key: str) -> int:
    r, _ = _apply([_item(key, gap_type="不会用", unit_type="chunk", skills=("说",))])
    return r[0]["gap_id"]


def _make_due(gap_id: int):
    with SessionLocal() as db:
        db.get(Gap, gap_id).due_at = datetime.now() - timedelta(minutes=1)
        db.commit()


def test_review_answer_pass_pushes_next_review_later():
    gap_id = _active_gap("hit the road")
    first = _gap(gap_id)
    assert first["stability"] == 2.0  # 主动问过：两天后第一次复习
    r = client.post(f"/api/review/{gap_id}/answer", data={"text": "Let's hit the road."})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["attempt"]["verdict"] == "pass" and body["attempt"]["mode"] == "text"
    assert body["gap"]["streak"] == 1 and body["gap"]["mastery"] == "独立说出"
    assert body["gap"]["stability"] > first["stability"]
    assert datetime.fromisoformat(body["gap"]["due_at"]) > datetime.fromisoformat(first["due_at"])


def test_review_fail_records_new_error_and_dispute_undoes_it():
    gap_id = _active_gap("call it a night")
    r = client.post(f"/api/review/{gap_id}/answer", data={"text": "wrong: I go home"}).json()
    assert r["attempt"]["verdict"] == "fail"
    assert [e["unit"] for e in r["new_errors"]] == ["时态-叙述过去用过去式"]
    obs_gap = r["new_errors"][0]["gap_id"]
    obs = next(g for g in client.get("/api/gaps", params={"status": ""}).json() if g["id"] == obs_gap)
    assert obs["encounters"][-1]["evidence_kind"] == "复习中出错"
    before = len(obs["encounters"])

    # 用户认为 AI 判错了 → 按用户判定重算，并撤掉这次留下的观察
    d = client.post(f"/api/review/attempts/{r['attempt']['id']}/dispute", json={"verdict": "pass", "reason": "我是对的"})
    assert d.status_code == 200
    assert d.json()["attempt"]["disputed"] and d.json()["attempt"]["ai_verdict"] == "fail"
    assert d.json()["gap"]["streak"] == 1
    remaining = [g for g in client.get("/api/gaps", params={"status": ""}).json() if g["id"] == obs_gap]
    assert not remaining or len(remaining[0]["encounters"]) == before - 1

    disputes = client.get("/api/review/disputes").json()
    assert any(x["id"] == r["attempt"]["id"] and x["dispute_reason"] == "我是对的" for x in disputes)


def test_dispute_only_latest_attempt():
    gap_id = _active_gap("break the ice")
    a1 = client.post(f"/api/review/{gap_id}/answer", data={"text": "break the ice"}).json()["attempt"]
    client.post(f"/api/review/{gap_id}/answer", data={"text": "break the ice again"})
    assert client.post(f"/api/review/attempts/{a1['id']}/dispute", json={"verdict": "fail"}).status_code == 400


def test_voice_answer_is_transcribed_and_judged():
    gap_id = _active_gap("on the house")
    r = client.post(f"/api/review/{gap_id}/answer", files={"audio": ("a.wav", WAV, "audio/wav")})
    assert r.status_code == 200, r.text
    attempt = r.json()["attempt"]
    assert attempt["mode"] == "voice" and attempt["answer_text"] and attempt["audio_url"]


def test_self_review_and_due_queue():
    gap_id = _active_gap("piece of cake")
    _make_due(gap_id)
    nxt = client.get("/api/review/next").json()
    assert nxt["due"] >= 1
    r = client.post(f"/api/review/{gap_id}/self", json={"result": "forgot"}).json()
    assert r["attempt"]["verdict"] == "fail" and r["gap"]["due_at"]
    # 答错的卡过一阵才到期（稳定度降到半天左右），不会马上又出现在队列里
    due_ids = []
    for _ in range(50):
        n = client.get("/api/review/next").json()
        if not n["gap"] or n["gap"]["id"] in due_ids:
            break
        due_ids.append(n["gap"]["id"])
        client.post(f"/api/review/{n['gap']['id']}/self", json={"result": "remembered"})
    assert gap_id not in due_ids
    assert client.get("/api/review/next").json()["due"] == 0
    assert client.get("/api/review/next", params={"ahead": "true"}).json()["gap"] is not None


def test_manual_status_changes_reset_schedule():
    gap_id = _active_gap("cut corners")
    client.post(f"/api/review/{gap_id}/self", json={"result": "remembered"})
    client.patch(f"/api/gaps/{gap_id}", json={"status": "solved"})
    g = client.patch(f"/api/gaps/{gap_id}", json={"status": "active"}).json()
    assert g["streak"] == 0 and g["stability"] == 2.0 and _days_until(datetime.fromisoformat(g["due_at"])) == 2


def test_listening_answers_do_not_create_grammar_observations():
    r, _ = _apply([_item("I'm swamped", gap_type="听不出", skills=("听",))])
    res = client.post(f"/api/review/{r[0]['gap_id']}/answer", data={"text": "wrong: I'm swamp"}).json()
    assert res["attempt"]["verdict"] == "fail" and res["new_errors"] == []


# ---------- 模块 3：GAP 管理 ----------

def _gap(gap_id: int) -> dict | None:
    return next((g for g in client.get("/api/gaps").json() if g["id"] == gap_id), None)


def test_edit_gap_fields_and_type_change_merges():
    r, _ = _apply([_item("run late", gap_type="看不懂"), _item("run late", gap_type="不会用", skills=("说",))])
    see, use = r[0]["gap_id"], r[1]["gap_id"]
    g = client.patch(f"/api/gaps/{see}", json={"recall_question": "新问题", "answer": "新答案", "skills": ["读", "听"]}).json()
    assert (g["recall_question"], g["answer"], g["skills"], g["merged"]) == ("新问题", "新答案", ["读", "听"], False)
    # 改成同一单元已有的类型 → 两张卡合成一张，遭遇合在一起
    g = client.patch(f"/api/gaps/{see}", json={"gap_type": "不会用"}).json()
    assert g["merged"] and g["id"] == use and len(g["encounters"]) == 2
    assert _gap(see) is None


def test_merge_units_keeps_slower_progress_and_alias():
    r, _ = _apply([_item("zone out", gap_type="不会用"), _item("zone it out", gap_type="不会用")])
    a, b = r[0]["gap_id"], r[1]["gap_id"]
    for _ in range(3):
        client.post(f"/api/review/{a}/self", json={"result": "remembered"})
    client.post(f"/api/review/{b}/self", json={"result": "remembered"})
    src_unit, dst_unit = _gap(b)["unit"]["id"], _gap(a)["unit"]["id"]
    assert client.post(f"/api/units/{src_unit}/merge", json={"into": dst_unit}).status_code == 200
    merged = _gap(a)
    assert merged["streak"] == 1 and len(merged["encounters"]) == 2 and len(merged["reviews"]) == 4
    assert _gap(b) is None
    # 以后模型再给出旧键，归到合并后的单元
    r2, _ = _apply([_item("zone it out", gap_type="不会用")])
    assert r2[0]["gap_id"] == a


def test_merge_observing_into_solved_reactivates():
    r, _ = _apply([_item("by the way", gap_type="不会用"), _item("btw", gap_type="不会用", strength="weak")])
    solved, obs = r[0]["gap_id"], r[1]["gap_id"]
    client.patch(f"/api/gaps/{solved}", json={"status": "solved"})
    client.post(f"/api/units/{_gap(obs)['unit']['id']}/merge", json={"into": _gap(solved)["unit"]["id"]})
    g = _gap(solved)
    assert g["status"] == "active" and g["streak"] == 0


def test_rename_unit_rekeys_and_detects_clash():
    r, _ = _apply([_item("bank#河岸的", unit_type="word", sense="河岸的"), _item("bank#银行", unit_type="word", sense="银行")])
    unit = _gap(r[0]["gap_id"])["unit"]
    assert client.patch(f"/api/units/{unit['id']}", json={"sense": "河岸"}).status_code == 200
    assert _gap(r[0]["gap_id"])["unit"]["key"] == "bank#河岸"
    r2, _ = _apply([_item("bank#河岸的", unit_type="word", sense="河岸的")])  # 旧键仍归到这里
    assert r2[0]["gap_id"] == r[0]["gap_id"]
    clash = client.patch(f"/api/units/{unit['id']}", json={"sense": "银行"})
    assert clash.status_code == 409


def test_not_duplicate_clears_flag():
    _apply([_item("take a rain check")])
    with SessionLocal() as db:
        conv = Conversation(source="text", title="t")
        db.add(conv)
        db.flush()
        batch = RecordBatch(conversation_id=conv.id)
        db.add(batch)
        db.flush()
        cands = extract.candidate_units(db, "take a rain check")
        r = extract.apply_items(db, conv, batch, [_item("take a raincheck")], cands, {}, {})
        db.commit()
    unit = _gap(r[0]["gap_id"])["unit"]
    assert unit["possible_dup_of"] and unit["possible_dup_display"] == "take a rain check"
    client.patch(f"/api/units/{unit['id']}", json={"not_duplicate": True})
    assert _gap(r[0]["gap_id"])["unit"]["possible_dup_of"] is None


def test_ignored_unit_skips_weak_but_keeps_strong():
    r, _ = _apply([_item("you know", strength="weak")])
    gap_id = r[0]["gap_id"]
    unit_id = _gap(gap_id)["unit"]["id"]
    client.patch(f"/api/units/{unit_id}", json={"ignored": True})
    assert _apply([_item("you know", strength="weak")])[0] == []
    assert len(_gap(gap_id)["encounters"]) == 1 and _gap(gap_id)["status"] == "observing"
    # 被忽略的观察不导出
    assert "you know" not in client.get("/api/export", params={"template": "general"}).text
    # 强证据照常记
    r3, _ = _apply([_item("you know", strength="strong")])
    assert r3[0]["gap_id"] == gap_id and r3[0]["status"] == "active"


def test_deleted_conversation_link_is_hidden():
    conv = new_conv("text")
    ask(conv, "what does 'hit the sack' mean")
    gap_ids = [g["gap_id"] for g in client.post(f"/api/conversations/{conv}/record").json()["gaps"]]
    assert _gap(gap_ids[0])["encounters"][-1]["conversation_id"] == conv
    client.delete(f"/api/conversations/{conv}")
    assert _gap(gap_ids[0])["encounters"][-1]["conversation_id"] is None


# ---------- 模块 4：对话体验 ----------

import json as _json  # noqa: E402

from app import llm, main  # noqa: E402


def _events(resp) -> list[dict]:
    return [_json.loads(line[6:]) for line in resp.text.split("\n\n") if line.startswith("data: ")]


def test_stream_reply_saves_both_messages():
    conv = new_conv("text")
    r = client.post(f"/api/conversations/{conv}/messages/stream", data={"text": "what does 'chill out' mean"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = _events(r)
    assert ev[0]["type"] == "user" and ev[-1]["type"] == "done"
    deltas = "".join(e["text"] for e in ev if e["type"] == "delta")
    assert len([e for e in ev if e["type"] == "delta"]) > 1 and ev[-1]["message"]["text"] == deltas.strip()
    msgs = client.get(f"/api/conversations/{conv}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_stream_error_withdraws_user_message(monkeypatch):
    def boom(*a, **k):
        raise llm.LLMError("模型调用失败：测试")
        yield  # noqa: unreachable  让它成为生成器

    monkeypatch.setattr(llm, "stream", boom)
    conv = new_conv("text")
    ev = _events(client.post(f"/api/conversations/{conv}/messages/stream", data={"text": "hi"}))
    assert [e["type"] for e in ev] == ["user", "error"]
    assert client.get(f"/api/conversations/{conv}").json()["messages"] == []


def test_history_sends_only_recent_images():
    conv = new_conv("screenshot")
    for i in range(3):
        ask(conv, f"图 {i}", image=True)
    with SessionLocal() as db:
        history = main._chat_history(db.get(Conversation, conv))
    images = [p for m in history if isinstance(m["content"], list) for p in m["content"] if p["type"] == "image_url"]
    assert len(images) == 2
    assert "较早的截图" in str(history[1]["content"])


def test_up_to_three_screenshots_in_one_message():
    conv = new_conv("screenshot")
    shot = lambda i: ("images", (f"s{i}.png", PNG, "image/png"))  # noqa: E731
    r = client.post(f"/api/conversations/{conv}/messages/stream", data={"text": "这几张里我哪里不会"},
                    files=[shot(i) for i in range(3)])
    assert r.status_code == 200, r.text
    user = client.get(f"/api/conversations/{conv}").json()["messages"][0]
    assert len(user["image_urls"]) == 3 and user["image_url"] == user["image_urls"][0]
    with SessionLocal() as db:
        history = main._chat_history(db.get(Conversation, conv))
    assert sum(p["type"] == "image_url" for m in history if isinstance(m["content"], list) for p in m["content"]) == 3
    too_many = client.post(f"/api/conversations/{conv}/messages/stream", data={"text": "x"}, files=[shot(i) for i in range(4)])
    assert too_many.status_code == 400


def test_dictation_only_returns_text():
    r = client.post("/api/transcribe", files={"audio": ("a.wav", WAV, "audio/wav")})
    assert r.status_code == 200 and r.json()["text"]
    assert client.post("/api/transcribe", files={"audio": ("a.wav", SILENT_WAV, "audio/wav")}).status_code == 400


def _batch_ids(conv: int) -> list[int]:
    return [b["id"] for b in client.get(f"/api/conversations/{conv}").json()["batches"]]


def test_record_card_and_undo_new_gaps():
    conv = new_conv("text")
    ask(conv, "what does 'ghosted' mean")
    gap_ids = [g["gap_id"] for g in client.post(f"/api/conversations/{conv}/record").json()["gaps"]]
    data = client.get(f"/api/conversations/{conv}").json()
    batch = data["batches"][0]
    assert batch["undoable"] and [g["gap_id"] for g in batch["results"]] == gap_ids
    assert all(m["batch_id"] == batch["id"] for m in data["messages"])
    assert client.post(f"/api/record-batches/{batch['id']}/undo").status_code == 200
    data = client.get(f"/api/conversations/{conv}").json()
    assert data["batches"] == [] and not any(m["recorded"] for m in data["messages"])
    assert all(_gap(i) is None for i in gap_ids)


def test_undo_restores_upgraded_gap():
    r1, _ = _apply([_item("hit me up", strength="weak")])
    r2, conv2 = _apply([_item("hit me up", strength="weak")])
    assert r2[0]["upgraded"] and _gap(r1[0]["gap_id"])["status"] == "active"
    client.post(f"/api/record-batches/{_batch_ids(conv2)[0]}/undo")
    g = _gap(r1[0]["gap_id"])
    assert g["status"] == "observing" and len(g["encounters"]) == 1


def test_undo_only_latest_batch():
    conv = new_conv("text")
    ask(conv, "what does 'salty' mean")
    client.post(f"/api/conversations/{conv}/record")
    ask(conv, "and 'lowkey'?")
    client.post(f"/api/conversations/{conv}/record")
    first, second = _batch_ids(conv)
    assert client.post(f"/api/record-batches/{first}/undo").status_code == 400
    assert client.post(f"/api/record-batches/{second}/undo").status_code == 200


def test_auto_title_and_search():
    conv = new_conv("screenshot")
    ask(conv, "", image=True)
    main._generate_title(conv)
    assert client.get(f"/api/conversations/{conv}").json()["title"] == "演示对话"
    conv2 = new_conv("text")
    ask(conv2, "how to say 摸鱼 in English")
    found = [c["id"] for c in client.get("/api/conversations", params={"q": "摸鱼"}).json()]
    assert conv2 in found and conv not in found


def test_tts_falls_back_to_browser():
    assert client.post("/api/tts", json={"text": "Let's split the bill."}).json() == {"audio_url": None}


# ---------- 模块 5：语音升级 ----------

from app import voice  # noqa: E402


def test_split_sentences():
    found, rest = voice.split_sentences("Oh! That sounds like fun. What did you order? I lov")
    assert found == ["Oh! That sounds like fun.", "What did you order?"] and rest == " I lov"
    found, rest = voice.split_sentences("你可以说 split the bill。意思是平摊账单！还有")
    assert found == ["你可以说 split the bill。", "意思是平摊账单！"] and rest == "还有"
    assert voice.split_sentences("It costs 3.5 dollars", final=True) == (["It costs 3.5 dollars"], "")


def test_write_wav():
    import wave as _wave
    from app import config
    name = voice.write_wav(b"\x00\x00" * 2400, 24000)
    with _wave.open(str(config.UPLOAD_DIR / name), "rb") as w:
        assert (w.getframerate(), w.getnframes()) == (24000, 2400)


def test_voice_stream_events():
    conv = new_conv("voice")
    r = client.post(f"/api/conversations/{conv}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")})
    assert r.status_code == 200
    ev = _events(r)
    types = [e["type"] for e in ev]
    assert types[-1] == "done" and "transcript" in types and types.count("sentence") >= 2
    assert ev[-1]["user"]["text"] == "I want split the bill with my friend." and ev[-1]["user"]["audio_url"]
    sentences = " ".join(e["text"] for e in ev if e["type"] == "sentence")
    assert "split the bill" in sentences
    msgs = client.get(f"/api/conversations/{conv}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_misheard_mark_reaches_extraction():
    conv = new_conv("voice")
    ev = _events(client.post(f"/api/conversations/{conv}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")}))
    ai_id = ev[-1]["assistant"]["id"]
    assert client.post(f"/api/messages/{ai_id}/misheard", json={"value": True}).json()["misheard"]
    with SessionLocal() as db:
        msgs = db.get(Conversation, conv).messages
        parts, _, _ = extract._build_prompt(msgs, [])
    assert any("没听懂" in p.get("text", "") for p in parts)
    res = client.post(f"/api/conversations/{conv}/record").json()
    listen = [g for g in res["gaps"] if g["gap_type"] == "听不出"]
    assert len(listen) == 1 and listen[0]["status"] == "active"  # 演示模式不会提炼出“听不出”，由程序补上
    assert client.post(f"/api/messages/{ai_id}/misheard", json={"value": False}).status_code == 200  # 记录后也能取消标记



# ---------- 模块 6：模板与导出 ----------

import io as _io  # noqa: E402
import zipfile as _zipfile  # noqa: E402

from app import templating  # noqa: E402
from app.models import AIFieldValue  # noqa: E402


def test_normalize_spec_drops_unknown_parts():
    spec = templating.normalize_spec({"group_by": "weird", "blocks": [
        {"label": "意思", "source": "answer"}, {"label": "颜色", "source": "color"}, {"source": "ai"}]})
    assert spec["group_by"] == "none" and [b["source"] for b in spec["blocks"]] == ["answer"]


def _blocks(t):
    return [b["label"] for b in t["spec"]["blocks"]]


def test_copy_edit_revise_and_restore_template():
    t = client.post("/api/templates", json={"source": "general", "name": "我的卡片"}).json()
    assert not t["builtin"] and t["versions"] == 1
    original = _blocks(t)
    # 手动调整：把最后一块挪到最前
    spec = t["spec"]
    spec["blocks"] = spec["blocks"][-1:] + spec["blocks"][:-1]
    t = client.put(f"/api/templates/{t['id']}", json={"spec": spec}).json()
    assert _blocks(t)[0] == original[-1] and t["versions"] == 2
    # 一句话让 AI 改（演示模式：去掉最后一块）
    r = client.post(f"/api/templates/{t['id']}/revise", json={"instruction": "最后那部分我不需要"}).json()
    assert r["changed"] and len(_blocks(r["template"])) == len(original) - 1
    versions = client.get(f"/api/templates/{t['id']}/versions").json()
    assert versions[0]["note"].startswith("AI 修改") and versions[0]["current"]
    # 退回到最初的版本
    first = versions[-1]["id"]
    t = client.post(f"/api/templates/{t['id']}/versions/{first}/restore").json()
    assert _blocks(t) == original and t["versions"] == 4
    assert client.put("/api/templates/general", json={"name": "x"}).status_code == 404  # 内置模板只读


def test_import_template_from_sample_and_ai_fields():
    _apply([_item("serendipity#意外发现", unit_type="word", sense="意外发现")])
    r = client.post("/api/templates/import", data={"text": "单词 / 音标 / 意思 / 例句"})
    assert r.status_code == 200, r.text
    t = r.json()["template"]
    assert any(b["source"] == "ai" for b in t["spec"]["blocks"]) and r.json()["notes"]
    p = client.get("/api/export/preview", params={"template": t["id"], "status": ""}).json()
    assert "AI 补充" in p["html"] and p["shown"] <= 5 and p["total"] >= p["shown"]
    with SessionLocal() as db:
        n = db.query(AIFieldValue).count()
    client.get("/api/export/preview", params={"template": t["id"], "status": ""})
    with SessionLocal() as db:
        assert db.query(AIFieldValue).count() == n  # 同一单元同一要求只生成一次


def test_export_formats():
    _apply([_item("cut to the chase", gap_type="不会用", skills=("说",))])
    md = client.get("/api/export", params={"template": "by_skill", "format": "md", "status": ""})
    assert md.headers["content-type"] == "application/zip"
    with _zipfile.ZipFile(_io.BytesIO(md.content)) as z:
        notes = z.read("notes.md").decode()
    assert "## 口语表达" in notes and "### cut to the chase" in notes
    xlsx = client.get("/api/export", params={"template": "table", "format": "xlsx", "status": ""})
    from openpyxl import load_workbook
    wb = load_workbook(_io.BytesIO(xlsx.content))  # Excel 不跟模板走：每个类别一张表
    assert wb.sheetnames == ["单词", "表达", "语法", "发音", "听力", "语用"]
    assert sum(ws.max_row - 1 for ws in wb.worksheets) > 0
    frag = client.get("/api/export", params={"template": "general", "format": "fragment"}).text
    assert not frag.lstrip().startswith("<!doctype") and "style=" in frag
    pdf = client.get("/api/export", params={"template": "general", "format": "pdf"}).text
    assert "print()" in pdf


# ---------- 模块 7：资料学习 ----------

import time as _time  # noqa: E402

from app import materials  # noqa: E402

SRT = """1
00:00:01,000 --> 00:00:04,000
Today we learn a useful phrase.

2
00:00:05,000 --> 00:00:09,000
I'd love to, but I'm swamped this week.

3
00:00:31,000 --> 00:00:35,000
swamped 的意思是忙得不可开交。
"""


def _wait_ready(mid: int) -> dict:
    for _ in range(100):
        m = client.get(f"/api/materials/{mid}").json()
        if m["status"] in ("ready", "failed"):
            return m
        _time.sleep(0.05)
    raise AssertionError("资料一直没有处理完")


def test_parse_subtitles_and_text():
    segs = materials.parse_subtitles(SRT)
    assert [s["t"] for s in segs] == [1, 31] and "swamped this week" in segs[0]["text"]
    timed = materials.parse_text("[00:10] hello there\n[01:05] second line")
    assert [s["t"] for s in timed] == [10, 65]
    plain = materials.parse_text("第一段内容。\n\n第二段内容。")
    assert [s["t"] for s in plain] == [None, None] and len(plain) == 2


def test_text_material_prepared_and_located():
    r = client.post("/api/materials", data={"title": "精讲第 1 期", "source_note": "某博主", "link": "https://example.com/v"},
                    files={"file": ("a.srt", SRT.encode(), "text/plain")})
    assert r.status_code == 200, r.text
    m = _wait_ready(r.json()["id"])
    assert m["status"] == "ready" and m["kind"] == "subtitle" and m["notes"]["expressions"]
    assert m["segments"][0]["label"] == "00:01"
    with SessionLocal() as db:
        mat = db.get(materials.Material, m["id"])
        assert materials.locate(mat, "I'm swamped this week") == 0
        assert materials.locate(mat, "完全无关的一句话 xyz") is None


def test_material_conversation_context_and_gap_source():
    mid = client.post("/api/materials", data={"title": "精讲第 2 期", "text": SRT}).json()["id"]
    _wait_ready(mid)
    conv = client.post("/api/conversations", json={"source": "voice", "material_id": mid}).json()
    assert conv["title"] == "精讲第 2 期"
    with SessionLocal() as db:
        history = main._chat_history(db.get(Conversation, conv["id"]))
    assert "swamped this week" in history[0]["content"] and "备课笔记" in history[0]["content"]
    # 打字提问 → 记录：遭遇关联到资料（演示模式的原句取用户话里的英文）
    client.post(f"/api/conversations/{conv['id']}/messages", data={"text": "I'm swamped this week 是什么意思"})
    gap_id = client.post(f"/api/conversations/{conv['id']}/record").json()["gaps"][0]["gap_id"]
    enc = _gap(gap_id)["encounters"][-1]
    assert enc["material"]["id"] == mid and enc["material"]["pos"] == "00:01"
    detail = client.get(f"/api/materials/{mid}").json()
    assert detail["gap_count"] == 1 and detail["gaps"][0]["id"] == gap_id and detail["conversations"]
    # 删除资料：GAP 和对话保留，只是不再关联
    assert client.delete(f"/api/materials/{mid}").status_code == 200
    assert _gap(gap_id)["encounters"][-1]["material"] is None


def test_audio_material_transcribed_by_chunks():
    r = client.post("/api/materials/audio", data={"title": "录屏一期"},
                    files=[("chunks", ("0.wav", WAV, "audio/wav")), ("chunks", ("1.wav", WAV, "audio/wav"))])
    assert r.status_code == 200, r.text
    m = _wait_ready(r.json()["id"])
    assert m["status"] == "ready" and [s["label"] for s in m["segments"]] == ["00:00", "01:00"]


def test_video_link_becomes_listening_material(monkeypatch):
    """贴视频链接：下载音频 → 逐分钟识别出词和时间 → 按句切；精听时 Iris 拿到停下位置附近的原文和词时间。"""
    def fake_download(url):
        name = f"mat-{uuid.uuid4().hex}.m4a"
        (config.UPLOAD_DIR / name).write_bytes(b"fake")
        return name, {"title": "黄河 · 四六级翻译", "uploader": "邹老师", "duration": 70}

    def fake_recognize(pcm, rate):  # 第 1 分钟两句，第 2 分钟一句（时间是这一分钟里的秒数）
        if len(pcm) > 20 * rate * 2:
            return [{"t": "第二长", "b": 1.0, "e": 1.6, "p": ""}, {"t": "要用", "b": 1.6, "e": 2.0, "p": ""},
                    {"t": " longest", "b": 2.1, "e": 2.6, "p": "。"}, {"t": " ancient", "b": 40.0, "e": 40.5, "p": "?"}]
        return [{"t": "好", "b": 0.5, "e": 0.8, "p": "。"}]

    monkeypatch.setattr(materials, "_download", fake_download)
    monkeypatch.setattr(materials, "_pcm16k", lambda path: b"\x01\x00" * (16000 * 70))
    monkeypatch.setattr(clips, "_recognize", fake_recognize)
    r = client.post("/api/materials/link", json={"url": "看这个 https://www.bilibili.com/video/BV1xx/?p=1"})
    assert r.status_code == 200, r.text
    m = _wait_ready(r.json()["id"])
    assert m["status"] == "ready" and m["title"] == "黄河 · 四六级翻译" and m["listen"] and m["link"].startswith("https://")
    data = client.get(f"/api/materials/{m['id']}/listen").json()
    assert [(s["s"], s["text"]) for s in data["sentences"]] == [(1.0, "第二长要用 longest。"), (40.0, "ancient?"), (60.5, "好。")]

    conv = client.post("/api/conversations").json()
    msg = client.post(f"/api/conversations/{conv['id']}/materials", json={"material_id": m["id"], "mode": "listen"}).json()
    assert msg["material"]["mode"] == "listen"
    with SessionLocal() as db:
        c = db.get(Conversation, conv["id"])
        at = main._chat_history(c, listen_pos=3.0)[0]["content"]
        nowhere = main._chat_history(c, listen=("open", m["id"]))[0]["content"]
        mini = main._chat_history(c, listen=("mini", m["id"]))[0]["content"]
        closed = main._chat_history(c)[0]["content"]
    assert "他停在 3.0 秒" in at and "longest。 2.10-2.60" in at and "[慢放:" in at
    assert "没有播放位置" in nowhere
    # 视频窗收起着、关了：不给原文，只告诉 Iris 最近听过哪些（她能用 [打开视频:编号] 打开）
    assert "longest" not in mini and f"编号 {m['id']}《黄河 · 四六级翻译》" in mini and "现在收起着" in mini
    assert "longest" not in closed and f"编号 {m['id']}《" in closed and "现在收起着" not in closed
    # 删除资料时整段音频一起删
    audio = config.UPLOAD_DIR / data["audio_url"].removeprefix("/uploads/")
    assert audio.exists() and client.delete(f"/api/materials/{m['id']}").status_code == 200 and not audio.exists()


def test_bilibili_link_uses_public_api(monkeypatch):
    """B 站链接（带分 P）走公开接口取音频，不用 yt-dlp 打开网页（服务器 IP 会被拦）。"""
    calls = []

    def fake_get(url, raw=False):
        calls.append(url)
        if raw:
            return b"audio-bytes"
        if "/view?" in url:
            return {"code": 0, "data": {"title": "黄河", "cid": 1, "duration": 100, "owner": {"name": "邹老师"},
                                        "pages": [{"cid": 1, "duration": 60, "part": "上"}, {"cid": 2, "duration": 40, "part": "下"}]}}
        return {"code": 0, "data": {"dash": {"audio": [{"bandwidth": 1, "baseUrl": "https://x/low"},
                                                       {"bandwidth": 9, "baseUrl": "https://x/high"}]}}}

    monkeypatch.setattr(materials, "_bili_get", fake_get)
    name, info = materials._download("https://www.bilibili.com/video/BV1gGpn6NEVE/?p=2&spm=1")
    assert info == {"title": "黄河 · 下", "uploader": "邹老师", "duration": 40,
                    "webpage_url": "https://www.bilibili.com/video/BV1gGpn6NEVE?p=2"}  # 展开后的地址，首页视频窗用它嵌入
    assert "cid=2" in calls[1] and calls[2] == "https://x/high"
    assert (config.UPLOAD_DIR / name).read_bytes() == b"audio-bytes"


def test_pages_and_scripts_are_revalidated():
    """手机 App 的 WebView 会一直用旧缓存：页面和前端代码要求每次先问服务器有没有新版。"""
    assert client.get("/static/app.js").headers.get("cache-control") == "no-cache"


def test_failed_material_cannot_be_attached():
    with SessionLocal() as db:
        busy = materials.Material(title="处理中", kind="text", segments=[{"t": None, "text": "x"}], status="preparing")
        bad = materials.Material(title="出错", kind="audio", segments=[], status="failed")
        db.add_all([busy, bad])
        db.commit()
        busy_id, bad_id = busy.id, bad.id
    # 还在备课的文字资料可以先附上（原文马上能用）；出错的不行
    assert client.post("/api/conversations", json={"source": "voice", "material_id": busy_id}).status_code == 200
    assert client.post("/api/conversations", json={"material_id": bad_id}).status_code == 400


def test_material_link_falls_back_to_unit_when_quote_is_the_question(monkeypatch):
    mid = client.post("/api/materials", data={"title": "精讲第 3 期", "text": SRT}).json()["id"]
    _wait_ready(mid)
    conv = client.post("/api/conversations", json={"source": "voice", "material_id": mid}).json()["id"]
    client.post(f"/api/conversations/{conv}/messages", data={"text": "刚才说很忙的那个词是什么意思"})
    fake = {"items": [
        {"unit": {"type": "word", "key": "swamped#忙得不可开交", "display": "swamped", "sense": "忙得不可开交"},
         "gap_type": "看不懂", "skills": ["听"], "evidence": {"strength": "strong", "kind": "提问"},
         "recall_question": "swamped 是什么意思？", "answer": "忙得不可开交",
         "encounter": {"scene": "看资料", "source_text": "刚才说很忙的那个词是什么意思", "question": "q", "attempts": []}},
        {"unit": {"type": "grammar", "key": "系动词be不能省略", "display": "系动词be不能省略"},
         "gap_type": "说错写错", "skills": ["说"], "evidence": {"strength": "weak", "kind": "首次出错"},
         "recall_question": "改正：I swamped", "answer": "I'm swamped",
         "encounter": {"scene": "练习", "source_text": "I swamped at work", "question": "q", "attempts": []}},
    ]}
    real = llm.complete
    monkeypatch.setattr(llm, "complete", lambda msgs, model=None: _json.dumps(fake) if "提炼" in str(msgs[0]["content"]) else real(msgs, model))
    gaps = client.post(f"/api/conversations/{conv}/record").json()["gaps"]
    word = _gap(next(g["gap_id"] for g in gaps if g["gap_type"] == "看不懂"))["encounters"][-1]
    assert word["material"]["pos"] == "00:01" and "swamped this week" in word["source_text"]
    grammar = _gap(next(g["gap_id"] for g in gaps if g["gap_type"] == "说错写错"))["encounters"][-1]
    assert grammar["material"] is None  # 用户自己说错的句子不关联资料



def test_organize_keeps_ai_extra_and_checks_evidence(monkeypatch):
    conv = new_conv("text")
    client.post(f"/api/conversations/{conv}/messages", data={"text": "what does lowball mean in 'that is a lowball offer'"})
    fake = {"items": [
        {"unit": {"type": "word", "key": "lowball#压低的报价", "display": "lowball", "sense": "压低的报价"},
         "category": "单词", "label": "不懂", "evidence": {"strength": "strong", "kind": "提问"},
         "recall_question": "lowball offer 是什么意思？", "answer": "故意压得很低的报价",
         "extra": "搭配：lowball sb（故意压价）\n易混：low-cost 是成本低",
         "encounter": {"scene": "聊天", "source_text": "that is a lowball offer", "question": "q", "attempts": [],
                       "level": "独立说出"}},
        {"unit": {"type": "chunk", "key": "split the bill", "display": "split the bill"},
         "category": "表达", "label": "说不出", "evidence": {"strength": "strong", "kind": "提问"},
         "recall_question": "AA 怎么说？", "answer": "split the bill",
         "encounter": {"scene": "聊天", "source_text": "Let's go Dutch on the dinner tonight, shall we", "question": "q",
                       "attempts": []}},
    ]}
    real = llm.complete
    monkeypatch.setattr(llm, "complete", lambda msgs, model=None: _json.dumps(fake) if "提炼" in str(msgs[0]["content"]) else real(msgs, model))
    gaps = client.post(f"/api/conversations/{conv}/record").json()["gaps"]
    word = _gap(next(g["gap_id"] for g in gaps if g["unit"] == "lowball"))
    assert word["unit"]["extra"].startswith("搭配：lowball sb")
    enc = word["encounters"][-1]
    assert enc["level"] == "已解释"  # 没有用户自己说的原话：不能算“独立说出”
    assert enc["source_text"] == "that is a lowball offer"  # 对话里真有这句：留着
    chunk = _gap(next(g["gap_id"] for g in gaps if g["unit"] == "split the bill"))
    assert chunk["encounters"][-1]["source_text"] is None  # 哪儿都找不到的原句：清空，不留编的


# ---------- 总的“记录” ----------

from app import record_all  # noqa: E402


def _wait_record_all():
    for _ in range(200):
        job = client.get("/api/record/status").json()
        if not job["running"]:
            return job
        _time.sleep(0.05)
    raise AssertionError("总记录一直没有完成")


def test_record_all_covers_new_and_continued_conversations():
    _wait_record_all()
    client.post("/api/record/all")
    _wait_record_all()  # 先把之前测试留下的未记录内容清掉
    a, b = new_conv("text"), new_conv("text")
    ask(a, "what does 'lowball' mean")
    ask(b, "what does 'ballpark' mean")
    client.post(f"/api/conversations/{b}/record")
    ask(b, "and 'ballpark figure'?")  # 记录过的对话又接着聊
    p = client.get("/api/record/pending").json()
    assert p["conversations"] >= 2 and p["messages"] >= 4
    client.post("/api/record/all")
    job = _wait_record_all()
    assert job["total"] >= 2 and job["done"] == job["total"] and not job["failed"]
    assert sum(job["summary"].values()) >= 2
    assert client.get("/api/record/pending").json()["conversations"] == 0
    batches = client.get(f"/api/conversations/{b}").json()["batches"]
    assert len(batches) == 2 and batches[-1]["undoable"]


def _apply_in(conv_id: int, items: list[dict]) -> list[dict]:
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id)
        batch = RecordBatch(conversation_id=conv.id)
        db.add(batch)
        db.flush()
        results = extract.apply_items(db, conv, batch, items, [], {}, {})
        db.commit()
        return results


def test_same_conversation_merges_into_one_encounter_and_undo_restores():
    conv = new_conv("text")
    r1 = _apply_in(conv, [_item("keep me posted", strength="weak", attempts=[{"text": "keep me post", "errors": []}])])
    gap_id = r1[0]["gap_id"]
    assert _gap(gap_id)["status"] == "observing"
    # 同一段对话的第二次记录：又追问了（强证据）→ 并到同一条遭遇，升级
    r2 = _apply_in(conv, [_item("keep me posted", strength="strong", attempts=[{"text": "keep me updated", "errors": []}])])
    assert r2[0]["merged"] and r2[0]["upgraded"]
    g = _gap(gap_id)
    assert len(g["encounters"]) == 1 and g["encounters"][0]["strength"] == "strong" and len(g["encounters"][0]["attempts"]) == 2
    assert g["status"] == "active"
    # 撤销第二次记录：遭遇恢复原样，状态回到观察中
    batch_id = client.get(f"/api/conversations/{conv}").json()["batches"][-1]["id"]
    assert client.post(f"/api/record-batches/{batch_id}/undo").status_code == 200
    g = _gap(gap_id)
    assert len(g["encounters"]) == 1 and g["encounters"][0]["strength"] == "weak" and len(g["encounters"][0]["attempts"]) == 1
    assert g["status"] == "observing"


def test_record_includes_earlier_context(monkeypatch):
    conv = new_conv("text")
    ask(conv, "what does 'touch base' mean")
    client.post(f"/api/conversations/{conv}/record")
    ask(conv, "can you give another example?")
    seen = {}
    real = llm.complete

    def spy(msgs, model=None):
        if "提炼" in str(msgs[0]["content"]):
            seen["prompt"] = str(msgs[1]["content"])
        return real(msgs, model)

    monkeypatch.setattr(llm, "complete", spy)
    client.post(f"/api/conversations/{conv}/record")
    assert "此前的对话" in seen["prompt"] and "touch base" in seen["prompt"]


def test_misheard_after_recording_records_listening_gap():
    conv = new_conv("voice")
    ev = _events(client.post(f"/api/conversations/{conv}/voice/stream", files={"audio": ("a.wav", WAV, "audio/wav")}))
    ai_id = ev[-1]["assistant"]["id"]
    client.post(f"/api/conversations/{conv}/record")
    r = client.post(f"/api/messages/{ai_id}/misheard", json={"value": True}).json()
    assert r["misheard"] and [g["gap_type"] for g in r["recorded"]] == ["听不出"]



def _apply_with_candidates(items, text):
    with SessionLocal() as db:
        conv = Conversation(source="text", title="t")
        db.add(conv)
        db.flush()
        batch = RecordBatch(conversation_id=conv.id)
        db.add(batch)
        db.flush()
        r = extract.apply_items(db, conv, batch, items, extract.candidate_units(db, text), {}, {})
        db.commit()
        return r


def test_sense_variants_share_one_unit():
    assert extract.unit_key("word", "lowball#故意报低价（lowball）") == "lowball#故意报低价"
    r1, _ = _apply([_item("quibble#故意报低价", unit_type="word", sense="故意报低价")])
    r2, _ = _apply([_item("quibble#故意报低价/压价", unit_type="word", sense="故意报低价/压价")])
    assert r1[0]["gap_id"] == r2[0]["gap_id"]  # 一个义项包含另一个：同一个单元
    r3 = _apply_with_candidates([_item("quibble#报低的价格", unit_type="word", sense="报低的价格")], "quibble")
    unit = _gap(r3[0]["gap_id"])["unit"]
    assert r3[0]["gap_id"] != r1[0]["gap_id"] and unit["possible_dup_of"]  # 部分相近：分开，但提示可能重复
    r4 = _apply_with_candidates([_item("quibble#诡辩", unit_type="word", sense="诡辩")], "quibble")
    assert _gap(r4[0]["gap_id"])["unit"]["possible_dup_of"] is None  # 完全不同的义项：分开，不提示


def test_same_conversation_follow_up_reuses_unit_despite_sense_wording():
    conv = new_conv("text")
    with SessionLocal() as db:
        c = db.get(Conversation, conv)
        b1 = RecordBatch(conversation_id=conv)
        db.add(b1)
        db.flush()
        r1 = extract.apply_items(db, c, b1, [_item("haggle#讨价还价", unit_type="word", sense="讨价还价")], [], {}, {})
        db.commit()
        units = [db.get(extract.Gap, r1[0]["gap_id"]).unit]
        b2 = RecordBatch(conversation_id=conv)
        db.add(b2)
        db.flush()
        r2 = extract.apply_items(db, c, b2, [_item("haggle#砍价", unit_type="word", sense="砍价", strength="strong")],
                                 [], {}, {}, units)
        db.commit()
    assert r2[0]["gap_id"] == r1[0]["gap_id"] and r2[0]["merged"]



# ---------- 统一对话：截图、打字、语音输入、资料随时混用 ----------

def _pdf(lines: list[str]) -> bytes:
    """手写一个最小的单页 PDF（Helvetica），每行一句。"""
    content = "BT /F1 12 Tf 72 720 Td " + " ".join(f"({l}) Tj 0 -16 Td" for l in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def _docx(paragraphs: list[str]) -> bytes:
    from docx import Document
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = _io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_pdf_and_word_materials():
    r = client.post("/api/materials", files={"file": ("第5期讲义.pdf", _pdf(["Lesson five: I am swamped this week.",
                                                                          "Swamped means very busy."]), "application/pdf")})
    assert r.status_code == 200, r.text
    m = _wait_ready(r.json()["id"])
    assert m["title"] == "第5期讲义" and m["kind"] == "pdf" and m["segments"][0]["label"] == "第 1 页"
    assert "swamped this week" in m["segments"][0]["text"]

    r = client.post("/api/materials", data={"title": "Word 讲义"},
                    files={"file": ("a.docx", _docx(["Go Dutch means split the bill.", "Let's go Dutch tonight."]),
                                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document")})
    assert r.status_code == 200, r.text
    m = _wait_ready(r.json()["id"])
    assert m["kind"] == "word" and "Let's go Dutch tonight." in m["segments"][0]["text"]

    # 扫描件（没有文字）、老的 .doc、坏文件：给出能看懂的提示
    scanned = client.post("/api/materials", files={"file": ("scan.pdf", _pdf([]), "application/pdf")})
    assert scanned.status_code == 400 and "扫描件" in scanned.json()["detail"]
    old = client.post("/api/materials", files={"file": ("old.doc", b"xx", "application/msword")})
    assert old.status_code == 400 and "另存为" in old.json()["detail"]
    assert client.post("/api/materials", files={"file": ("bad.docx", b"not a zip", "application/octet-stream")}).status_code == 400


def _text_material(title: str, text: str) -> int:
    mid = client.post("/api/materials", data={"title": title, "text": text}).json()["id"]
    _wait_ready(mid)
    return mid


def test_attach_several_materials_latest_gets_full_text():
    a = _text_material("资料甲", "Alpha lesson: I'm swamped this week.")
    b = _text_material("资料乙", "Beta lesson: let's go Dutch.")
    cid = new_conv()
    assert ask(cid, "hi").status_code == 200
    first = client.post(f"/api/conversations/{cid}/materials", json={"material_id": a}).json()
    assert first["role"] == "material" and first["material"]["title"] == "资料甲"
    client.post(f"/api/conversations/{cid}/materials", json={"material_id": b})

    def system():
        with SessionLocal() as db:
            return main._chat_history(db.get(Conversation, cid))[0]["content"]

    sys1 = system()
    assert "go Dutch" in sys1 and "Alpha lesson" not in sys1 and "资料甲" in sys1  # 最近的给全文，早的只给笔记
    # 再次附上较早的资料：它变成最近的；连着附同一份不会重复
    client.post(f"/api/conversations/{cid}/materials", json={"material_id": a})
    again = client.post(f"/api/conversations/{cid}/materials", json={"material_id": a}).json()
    conv = client.get(f"/api/conversations/{cid}").json()
    assert [m["title"] for m in conv["materials"]] == ["资料乙", "资料甲"]
    assert sum(1 for m in conv["messages"] if m["role"] == "material") == 3 and again["id"] == conv["messages"][-1]["id"]
    assert "Alpha lesson" in system() and "Beta lesson" not in system()

    # 附资料的提示并进下一条用户消息，不会出现连着两条 user
    ask(cid, "I'm swamped this week 什么意思")
    with SessionLocal() as db:
        history = main._chat_history(db.get(Conversation, cid))
    roles = [x["role"] for x in history]
    assert all(not (x == y == "user") for x, y in zip(roles, roles[1:]))
    assert "附上了学习资料《资料甲》" in str(history[-2]["content"])

    # 附资料不算“未记录”；记录时原句关联到最近附上的资料
    listed = next(c for c in client.get("/api/conversations").json() if c["id"] == cid)
    assert listed["has_material"] and listed["pending"] == 4
    gap_id = client.post(f"/api/conversations/{cid}/record").json()["gaps"][0]["gap_id"]
    assert _gap(gap_id)["encounters"][-1]["material"]["id"] == a
    assert next(c for c in client.get("/api/conversations").json() if c["id"] == cid)["pending"] == 0


def test_voice_input_in_chat_streams_text_reply():
    cid = new_conv()
    ask(cid, "先打字问一句", image=True)
    r = client.post(f"/api/conversations/{cid}/messages/stream", data={"text": ""},
                    files={"audio": ("s.wav", WAV, "audio/wav")})
    assert r.status_code == 200
    events = [_json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]
    kinds = [e["type"] for e in events]
    assert kinds[0] == "user" and "transcript" in kinds and kinds[-1] == "done"
    heard = next(e["text"] for e in events if e["type"] == "transcript")
    conv = client.get(f"/api/conversations/{cid}").json()
    user = conv["messages"][-2]
    assert user["audio_url"] and user["text"] == heard and conv["messages"][-1]["audio_url"] is None  # 文字回复
    listed = next(c for c in client.get("/api/conversations").json() if c["id"] == cid)
    assert listed["has_audio"] and listed["has_image"]

    # 本轮录音以原声发给模型，历史里的录音只发文字
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        live = main._chat_history(c, live_audio_id=c.messages[-2].id)
        later = main._chat_history(c)
    assert any(p.get("type") == "input_audio" for p in live[-2]["content"])
    assert not any(p.get("type") == "input_audio" for p in later[-2]["content"])


def test_switch_to_voice_mode_keeps_context():
    cid = new_conv()
    ask(cid, "Normal University 里的 normal 是什么意思？", image=True)
    assert client.patch(f"/api/conversations/{cid}", json={"source": "voice"}).json()["source"] == "voice"
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        voice_h = main._chat_history(c, voice_mode=True)
        text_h = main._chat_history(c)
    assert "现在是语音对话" in voice_h[0]["content"] and "现在是语音对话" not in text_h[0]["content"]
    assert "normal" in str(voice_h[1]["content"])  # 截图时的提问照样在上下文里
    r = client.post(f"/api/conversations/{cid}/voice/stream", files={"audio": ("s.wav", WAV, "audio/wav")})
    assert r.status_code == 200 and '"type": "done"' in r.text



def test_tts_stream_needs_server_tts_and_picks_protocol(monkeypatch):
    from app import config, tts
    assert client.post("/api/tts/stream", json={"text": "hello"}).status_code == 400  # 演示模式由设备朗读
    monkeypatch.setattr(config, "TTS_API_URL", "")
    monkeypatch.setattr(config, "TTS_MODEL", "qwen-audio-3.1-tts-flash")
    url, body = tts._request("hi")
    assert url.endswith("/audio/tts/SpeechSynthesizer") and body["input"]["format"] == "pcm"
    monkeypatch.setattr(config, "TTS_MODEL", "qwen3-tts-flash")
    url, body = tts._request("hi")
    assert url.endswith("/multimodal-generation/generation") and body["input"]["language_type"] == "Auto"
    long = "This is a sentence that keeps going. " * 30 + "最后一句中文。"
    pieces = tts.split_text(long)
    assert len(pieces) > 1 and all(len(x) <= tts.CHUNK_CHARS for x in pieces) and pieces[-1].endswith("最后一句中文。")



# ---------- 改正直接标在原句上 ----------

from app import correct  # noqa: E402


def test_locate_edits_on_word_boundaries():
    text = "I have a dog and a apple, I’m very busy recently."
    edits = correct.locate(text, [
        {"type": "error", "original": "a apple", "replacement": "an apple"},
        {"type": "style", "original": "I'm very busy recently", "replacement": "I've been really busy lately"},  # 弯引号也能对上
        {"type": "error", "original": "not in the text", "replacement": "x"},  # 找不到就不标
        {"type": "style", "original": "dog", "replacement": "puppy"},
        {"type": "style", "original": "have", "replacement": "own"},  # 不地道最多 2 处
    ])
    assert [(e["type"], text[e["start"]:e["end"]]) for e in edits] == [
        ("style", "dog"), ("error", "a apple"), ("style", "I’m very busy recently")]
    only_a = correct.locate("I have a apple", [{"type": "error", "original": "a", "replacement": "an"}])
    assert only_a[0]["start"] == 7  # 不会匹配到 have 里的 a
    assert correct.needs_check("lowball 是什么意思") and correct.needs_check("I go school") and not correct.needs_check("？")


def test_text_message_gets_correction_and_follow_up_context():
    cid = new_conv()
    r = client.post(f"/api/conversations/{cid}/messages/stream", data={"text": "I have a apple and I'm very busy recently"})
    events = [_json.loads(line[6:]) for line in r.text.split("\n\n") if line.startswith("data: ")]
    fix = next(e for e in events if e["type"] == "correction")
    assert [x["type"] for x in fix["correction"]["edits"]] == ["error", "style"]
    user = client.get(f"/api/conversations/{cid}").json()["messages"][0]
    assert user["correction"] == fix["correction"]
    # 中文提问：不标错（mock 模型给空改动），但也查一遍，好给出英文版
    ask(cid, "那 lowball 是什么意思")
    assert client.get(f"/api/conversations/{cid}").json()["messages"][2]["correction"]["edits"] == []
    # 模型的上下文和提炼都知道标过哪些改正（用户追问时才知道在问哪处）
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        history = main._chat_history(c)
        parts, _, _ = extract._build_prompt([m for m in c.messages], [])
    assert "a apple → an apple（错误）" in str(history[1]["content"])
    assert any("【系统标出：a apple → an apple（错误）" in p.get("text", "") for p in parts)


def test_slow_correction_comes_after_the_reply(monkeypatch):
    # 纠错比回答慢：回答先收尾（done），纠错之后补发，也照样存进消息
    import time
    real = correct.check
    monkeypatch.setattr(correct, "check", lambda *a, **k: (time.sleep(0.5), real(*a, **k))[1])
    cid = new_conv()
    r = client.post(f"/api/conversations/{cid}/messages/stream", data={"text": "I have a apple"})
    types = [_json.loads(line[6:])["type"] for line in r.text.split("\n\n") if line.startswith("data: ")]
    assert types.index("done") < types.index("correction")
    user = client.get(f"/api/conversations/{cid}").json()["messages"][0]
    assert user["correction"]["edits"][0]["original"] == "a apple"


def test_voice_transcripts_get_corrected():
    # 演示转写是 “I want split the bill with my friend.”
    cid = new_conv()
    r = client.post(f"/api/conversations/{cid}/messages/stream", data={"text": ""}, files={"audio": ("s.wav", WAV, "audio/wav")})
    assert '"type": "correction"' in r.text
    cid2 = new_conv("voice")
    r = client.post(f"/api/conversations/{cid2}/voice/stream", files={"audio": ("s.wav", WAV, "audio/wav")})
    fix = next(_json.loads(l[6:]) for l in r.text.split("\n\n") if '"type": "correction"' in l)
    assert fix["correction"]["edits"][0]["replacement"] == "want to split"
    for c in (cid, cid2):
        user = client.get(f"/api/conversations/{c}").json()["messages"][0]
        assert user["correction"]["edits"][0]["original"] == "want split"



def test_follow_up_question_about_a_fix_is_not_checked_again():
    cid = new_conv()
    r = client.post(f"/api/conversations/{cid}/messages/stream",
                    data={"text": "为什么“a apple”要改成“an apple”？", "check": "false"})
    assert '"type": "correction"' not in r.text
    assert client.get(f"/api/conversations/{cid}").json()["messages"][0]["correction"] is None



def test_current_message_is_in_model_history(monkeypatch):
    seen = []
    real = llm.stream
    monkeypatch.setattr(llm, "stream", lambda msgs, model=None: (seen.append(msgs), real(msgs, model))[1])
    cid = new_conv()
    ask(cid, "first question")
    client.post(f"/api/conversations/{cid}/messages/stream", data={"text": "second question here"})
    assert "second question here" in str(seen[-1][-1]["content"]) and seen[-1][-1]["role"] == "user"



def test_markdown_symbols_are_not_spoken():
    from app import tts
    assert tts.speakable("*The Day After Tomorrow*!") == "The Day After Tomorrow!"
    assert tts.speakable("**lowball** 的意思是 `压价`，~~不是~~ 见 [词典](https://x.y)") == "lowball 的意思是 压价，不是 见 词典"
    assert tts.speakable("# 标题\n- 第一条\n* 第二条\n> 引用") == "标题\n第一条\n第二条\n引用"
    assert tts.speakable("_really_ busy, but snake_case_name stays") == "really busy, but snake_case_name stays"
    assert tts.speakable("***") == "" and list(tts.stream_pcm("**")) == []  # 只有符号就不发请求



# ---------- 删除对话 ----------

def _wait_job():
    for _ in range(200):
        job = client.get("/api/record/status").json()
        if not job["running"]:
            return job
        _time.sleep(0.05)
    raise AssertionError("任务一直没结束")


def test_delete_conversations_removes_files_keeps_gaps():
    from app import config
    cid = new_conv()
    ask(cid, "what does 'brunch' mean", image=True)
    gap_id = client.post(f"/api/conversations/{cid}/record").json()["gaps"][0]["gap_id"]
    image = client.get(f"/api/conversations/{cid}").json()["messages"][0]["image_url"].split("/")[-1]
    assert _gap(gap_id)["encounters"][-1]["image_url"]
    other = new_conv()
    ask(other, "hello there")
    r = client.post("/api/conversations/delete", json={"ids": [cid, other]})
    assert r.json() == {"deleted": 2}
    assert client.get(f"/api/conversations/{cid}").status_code == 404
    assert not (config.UPLOAD_DIR / image).exists()  # 截图文件一起删掉
    enc = _gap(gap_id)["encounters"][-1]
    assert enc["image_url"] is None and enc["conversation_id"] is None and enc["source_text"]  # GAP 和文字上下文保留


def test_record_first_then_delete_skips_failures(monkeypatch):
    ok, bad = new_conv(), new_conv()
    ask(ok, "what does 'jaywalk' mean")
    ask(bad, "what does 'kerfuffle' mean")
    real = extract.record

    def flaky(db, conv, **kw):
        if conv.id == bad:
            raise llm.LLMError("模型出错")
        return real(db, conv, **kw)

    monkeypatch.setattr(extract, "record", flaky)
    r = client.post("/api/conversations/delete", json={"ids": [ok, bad], "record_first": True})
    assert r.status_code == 200
    job = _wait_job()
    assert job["delete_after"] and job["deleted"] == 1 and job["summary"]["new"] == 1
    assert client.get(f"/api/conversations/{ok}").status_code == 404
    assert client.get(f"/api/conversations/{bad}").status_code == 200  # 整理失败的不删


# ---------- 资料原声片段 ----------

import wave as _wave  # noqa: E402

from app import clips, config  # noqa: E402


def _words(text: str, start: float, step: float = 0.3) -> list[dict]:
    """按识别结果的样子造词：词前带空格，句末标点放在 p 里。"""
    out = []
    for i, w in enumerate(text.split()):
        p = w[-1] if w[-1] in ".,?!" else ""
        out.append({"t": (" " if i else "") + w.rstrip(".,?!"), "b": start + i * step, "e": start + i * step + 0.25, "p": p})
    return out


def test_find_span_locates_quote_and_falls_back_to_expression():
    words = (_words("Today we're talking about phrasal verbs.", 10.0)
             + _words("I'm exhausted, I'm gonna hit the sack.", 13.0)
             + _words("That just means going to bed.", 16.0))
    # 原句：识别结果和原文略有出入也能对上
    start, end = clips.find_span(words, "I’m exhausted! I am gonna hit the sack", ["hit the sack"])
    # 前后留白切在和邻词之间停顿的中点，不带进别的词
    assert (round(start, 3), round(end, 3)) == (12.375, 15.525)
    # 原句是整段（太长）：截表达所在的那句
    long_quote = " ".join(["blah"] * 200)
    start, end = clips.find_span(words, long_quote, ["hit the sack"])
    assert (round(start, 3), round(end, 3)) == (12.375, 15.525)
    # 都找不到：不截
    assert clips.find_span(words, "completely unrelated sentence here", ["serendipity"]) is None
    # 中英混合
    zh = [{"t": c, "b": 30 + i * 0.2, "e": 30 + i * 0.2 + 0.15, "p": ""} for i, c in enumerate("这个词叫做")] + _words("swamped.", 31.0)
    assert clips.find_span(zh, "这个词叫做 swamped", [])[0] == 29.0


def test_audio_material_gap_gets_original_clip(monkeypatch):
    rate = 16000
    chunks = [voice.write_wav(b"\x01\x00" * rate * 60, rate, f"mat-test-{uuid.uuid4().hex}.wav") for _ in range(2)]
    with SessionLocal() as db:
        m = materials.Material(title="原声一期", kind="audio", status="ready", audio_chunks=chunks,
                               segments=[{"t": 0, "text": "Hey guys welcome back."},
                                         {"t": 60, "text": "I'm exhausted, I'm gonna hit the sack. That means going to bed."}],
                               notes={"summary": "", "sections": [], "expressions": []})
        db.add(m)
        db.commit()
        mid = m.id
    calls = []

    def fake_recognize(pcm, r):
        calls.append(len(pcm) / 2 / r)
        return _words("I'm exhausted, I'm gonna hit the sack.", 12.0)  # 窗口从 52 秒开始 → 原句在 64 秒

    monkeypatch.setattr(clips, "enabled", lambda: True)
    monkeypatch.setattr(clips, "_recognize", fake_recognize)
    monkeypatch.setattr(clips, "_jobs", type("Now", (), {"submit": staticmethod(lambda f, *a: f(*a))})())
    fake = {"items": [{
        "unit": {"type": "chunk", "key": "hit the sack#去睡觉", "display": "hit the sack", "sense": "去睡觉"},
        "gap_type": "听不出", "skills": ["听"], "evidence": {"strength": "strong", "kind": "提问"},
        "recall_question": "听写这句", "answer": "I'm gonna hit the sack",
        "encounter": {"scene": "看资料", "source_text": "I'm gonna hit the sack", "question": "q", "attempts": []}}]}
    real = llm.complete
    monkeypatch.setattr(llm, "complete", lambda msgs, model=None: _json.dumps(fake) if "提炼" in str(msgs[0]["content"]) else real(msgs, model))

    conv = client.post("/api/conversations", json={"material_id": mid}).json()["id"]
    client.post(f"/api/conversations/{conv}/messages", data={"text": "hit the sack 那句没听清"})
    gap_id = client.post(f"/api/conversations/{conv}/record").json()["gaps"][0]["gap_id"]
    enc = _gap(gap_id)["encounters"][-1]
    assert enc["material"]["pos"] == "01:00" and enc["clip_url"].startswith("/uploads/clip-")
    assert calls == [68.0]  # 第 2 段（60 秒）加上前一段末尾 8 秒
    clip = config.UPLOAD_DIR / enc["clip_url"].rsplit("/", 1)[1]
    with _wave.open(str(clip)) as w:
        seconds = w.getnframes() / w.getframerate()
    assert abs(seconds - 2.6) < 0.01  # 原句 64.6–66.05 秒；前面切在和 exhausted 之间，后面没有词，留 1 秒
    with SessionLocal() as db:
        assert "1" in db.get(materials.Material, mid).word_times  # 识别结果缓存起来

    # 删除 GAP：片段跟着删
    client.delete(f"/api/gaps/{gap_id}")
    assert not clip.exists()

    # 再记一次，然后删资料：原音频和片段都删，GAP 只留文字
    client.post(f"/api/conversations/{conv}/messages", data={"text": "再问一次 hit the sack"})
    gap_id = client.post(f"/api/conversations/{conv}/record").json()["gaps"][0]["gap_id"]
    enc = _gap(gap_id)["encounters"][-1]
    assert len(calls) == 1  # 用的是缓存
    clip = config.UPLOAD_DIR / enc["clip_url"].rsplit("/", 1)[1]
    assert clip.exists()
    client.delete(f"/api/materials/{mid}")
    assert not clip.exists() and not any((config.UPLOAD_DIR / c).exists() for c in chunks)
    enc = _gap(gap_id)["encounters"][-1]
    assert enc["clip_url"] is None and enc["source_text"] == "I'm gonna hit the sack"


def test_clip_disabled_in_mock_mode(monkeypatch):
    assert not clips.enabled()  # 演示模式没有识别模型，不截原声，听力卡退回合成音
    monkeypatch.setattr(clips, "_jobs", type("Fail", (), {"submit": staticmethod(lambda *a: 1 / 0)})())
    clips.start([1, 2])  # 不会派任务


# ---------- 陪我聊、图片资料 ----------

def _sse_events(r) -> list[dict]:
    return [_json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


def test_attach_material_with_mode_and_discussion_prompt():
    mid = client.post("/api/materials", data={"title": "小说一章", "text": SRT}).json()["id"]
    _wait_ready(mid)
    cid = new_conv()
    ask_msg = client.post(f"/api/conversations/{cid}/materials", json={"material_id": mid}).json()
    assert ask_msg["material"]["mode"] == "ask"
    with SessionLocal() as db:
        assert "边看边听" in main._chat_history(db.get(Conversation, cid))[0]["content"]
    # 同一份资料换成“陪我聊”：新附上一次，提示词换成讨论规则
    talk = client.post(f"/api/conversations/{cid}/materials", json={"material_id": mid, "mode": "discuss"}).json()
    assert talk["id"] != ask_msg["id"] and talk["material"]["mode"] == "discuss"
    again = client.post(f"/api/conversations/{cid}/materials", json={"material_id": mid, "mode": "discuss"}).json()
    assert again["id"] == talk["id"]
    with SessionLocal() as db:
        system = main._chat_history(db.get(Conversation, cid))[0]["content"]
    assert "读书会" in system and "边看边听" not in system and "swamped this week" in system


def test_discussion_opener_text_mode_and_pending():
    mid = client.post("/api/materials", data={"title": "新闻一则", "text": SRT}).json()["id"]
    _wait_ready(mid)
    assert client.post(f"/api/conversations/{new_conv()}/opener").status_code == 400  # 没附资料
    cid = client.post("/api/conversations", json={"material_id": mid, "material_mode": "discuss"}).json()["id"]
    events = _sse_events(client.post(f"/api/conversations/{cid}/opener"))
    assert any(e["type"] == "delta" for e in events) and events[-1]["type"] == "done"
    opener = events[-1]["assistant"]
    assert opener["role"] == "assistant" and opener["text"]
    # 只有 AI 的开场白：不算未记录，也记不了
    conv = next(c for c in client.get("/api/conversations").json() if c["id"] == cid)
    assert conv["pending"] == 0
    assert client.post(f"/api/conversations/{cid}/record").status_code == 400
    with SessionLocal() as db:
        assert cid not in [p["id"] for p in record_all.pending(db)]
    # 历史里开场白前面补上“请你先开个头”，用户和 AI 依次交替
    client.post(f"/api/conversations/{cid}/messages", data={"text": "I think the story is very interesting"})
    with SessionLocal() as db:
        history = main._chat_history(db.get(Conversation, cid))
    roles = [m["role"] for m in history]
    assert roles == ["system", "user", "assistant", "user", "assistant"]
    assert "先开个头" in str(history[1]["content"]) and "小说" not in str(history[1]["content"])
    assert next(c for c in client.get("/api/conversations").json() if c["id"] == cid)["pending"] == 3


def test_discussion_opener_voice_mode_streams_sentences():
    mid = client.post("/api/materials", data={"title": "短篇", "text": SRT}).json()["id"]
    _wait_ready(mid)
    cid = client.post("/api/conversations", json={"source": "voice", "material_id": mid, "material_mode": "discuss"}).json()["id"]
    events = _sse_events(client.post(f"/api/conversations/{cid}/opener"))
    kinds = {e["type"] for e in events}
    assert "sentence" in kinds and "delta" not in kinds and events[-1]["type"] == "done"
    with SessionLocal() as db:
        history = main._chat_history(db.get(Conversation, cid), voice_mode=True, opener=True)
    assert "语音对话" in history[0]["content"] and "读书会" in history[0]["content"]


def test_image_material_ocr_then_prepared():
    files = [("images", ("p1.png", PNG, "image/png")), ("images", ("p2.png", PNG, "image/png"))]
    r = client.post("/api/materials/images", data={"title": "报纸一版"}, files=files)
    assert r.status_code == 200, r.text
    m = _wait_ready(r.json()["id"])
    assert m["status"] == "ready" and m["kind"] == "image" and len(m["images"]) == 2
    labels = [s["label"] for s in m["segments"]]
    assert labels[0] == "图 1" and "图 2" in labels and "new library downtown" in m["segments"][1]["text"]
    # 只收图片
    bad = client.post("/api/materials/images", data={"title": "x"}, files=[("images", ("a.txt", b"hi", "text/plain"))])
    assert bad.status_code == 400
    # 删资料时原图一起删
    paths = [config.UPLOAD_DIR / u.rsplit("/", 1)[1] for u in m["images"]]
    assert all(p.exists() for p in paths)
    client.delete(f"/api/materials/{m['id']}")
    assert not any(p.exists() for p in paths)


# ---------- 对话中顺带复习 ----------

from datetime import time as _dtime  # noqa: E402

from app import weave  # noqa: E402
from app.models import Gap, Message, ReviewAttempt  # noqa: E402
from sqlalchemy import select  # noqa: E402

LONG_AGO = datetime(2000, 1, 1)


def _make_gap(display, gap_type="不会用", recall=None, answer=None, due=LONG_AGO, unit_type="chunk", conv_id=None):
    with SessionLocal() as db:
        conv = db.get(Conversation, conv_id) if conv_id else Conversation(title="旧对话")
        db.add(conv)
        db.flush()
        batch = RecordBatch(conversation_id=conv.id)
        db.add(batch)
        db.flush()
        item = {"unit": {"type": unit_type, "key": display, "display": display}, "gap_type": gap_type, "skills": ["说"],
                "evidence": {"strength": "strong", "kind": "提问"}, "recall_question": recall or f"{display} 怎么说？",
                "answer": answer or display, "encounter": {"scene": "s", "source_text": None, "question": "q", "attempts": []}}
        gap = db.get(Gap, extract.apply_items(db, conv, batch, [item], [], {}, {})[0]["gap_id"])
        gap.status, gap.due_at = "active", due
        db.commit()
        return gap.id


def test_weave_targets_pick_due_output_gaps_and_go_into_prompt():
    cid = new_conv()
    a = _make_gap("call it quits", recall="想说“到此为止，不干了”怎么说？")
    b = _make_gap("ubiquitous", gap_type="看不懂")  # 看不懂的不挑
    c = _make_gap("rain check", conv_id=cid)  # 这段对话里刚学的不挑
    later = _make_gap("touch base", due=datetime.now() + timedelta(days=20))  # 很久以后才到期的不挑
    with SessionLocal() as db:
        conv = db.get(Conversation, cid)
        picked = [g.id for g in weave.targets(db, conv)]
        assert picked[0] == a and b not in picked and c not in picked and later not in picked
        assert len(picked) <= weave.MAX_TARGETS
        system = main._chat_history(conv)[0]["content"]
    assert "顺带复习（不要告诉学生）" in system and "到此为止，不干了" in system and "不要教、不要提示" in system and "call it quits" not in system


def test_chat_review_pass_used_fail_echo_and_undo(monkeypatch):
    soon = datetime.combine(date.today() + timedelta(days=2), _dtime.min)
    p = _make_gap("call it a night")
    u = _make_gap("hit the hay", due=soon)
    f = _make_gap("第三人称单数", gap_type="说错写错", unit_type="grammar", answer="主语是第三人称单数时动词加 s")
    e = _make_gap("on the fence")
    s_ = _make_gap("I'm swamped")
    cid = new_conv()
    with SessionLocal() as db:
        db.add_all([
            Message(conversation_id=cid, role="user", text="I'm so tired, let's call it a night."),
            Message(conversation_id=cid, role="assistant", text="Sure! Are you still on the fence about the trip?"),
            Message(conversation_id=cid, role="user", text="Yes, I'm on the fence about it."),
            Message(conversation_id=cid, role="user", text="I want to hit the hay now. My sister go to bed early too.",
                    correction={"edits": [{"type": "error", "start": 39, "end": 41, "original": "go", "replacement": "goes"}]}),
            Message(conversation_id=cid, role="user", text="I'm really busy these days."),  # 没用 swamped，但没说错
        ])
        db.commit()
        before = {g.id: schedule.snapshot(g) for g in db.scalars(select(Gap).where(Gap.id.in_([p, u, f, e, s_])))}
        counts = {g.id: g.review_count for g in db.scalars(select(Gap).where(Gap.id.in_([p, u, f, e, s_])))}
    ids = [p, u, f, e, s_]
    monkeypatch.setattr(weave, "targets", lambda db, conv=None, now=None: [db.get(Gap, i) for i in ids])
    fake = {"items": [], "reviews": [
        {"gap_id": p, "result": "pass", "quote": "let's call it a night", "note": "自己想到了"},
        {"gap_id": u, "result": "pass", "quote": "I want to hit the hay now", "note": "用对了"},
        {"gap_id": f, "result": "fail", "quote": "My sister go to bed early", "note": "又漏了 s"},
        {"gap_id": e, "result": "pass", "quote": "I'm on the fence about it", "note": "跟着 AI 说的"},
        {"gap_id": s_, "result": "fail", "quote": "I'm really busy these days", "note": "没用 swamped"},
        {"gap_id": 999999, "result": "pass", "quote": "x"},
    ]}
    seen = {}
    real = llm.complete

    def fake_complete(msgs, model=None):
        if "提炼" in str(msgs[0]["content"]):
            seen["prompt"] = str(msgs[1]["content"])
            return _json.dumps(fake)
        return real(msgs, model)

    monkeypatch.setattr(llm, "complete", fake_complete)
    results = client.post(f"/api/conversations/{cid}/record").json()["gaps"]
    assert f"gap_id={p}" in seen["prompt"] and "复习的判断" in seen["prompt"]
    by = {r["gap_id"]: r for r in results}
    assert by[p]["review"] == "pass" and by[u]["review"] == "pass" and by[f]["review"] == "fail"
    assert e not in by  # AI 刚说过，学生跟着说不算
    assert s_ not in by  # 换了别的说法、句子本身没错：不算用错
    with SessionLocal() as db:
        gp, gu, gf = db.get(Gap, p), db.get(Gap, u), db.get(Gap, f)
        assert gp.step == 1 and gp.due_at > datetime.now() and gp.review_count == counts[p] + 1
        assert gp.used_days == [daily.day_key()]  # 自己用对了：记下这一天
        assert gu.review_count == counts[u] + 1 and gu.stability > 2.0  # 没到期也算：自己用对是最强的证据
        assert gf.streak == 0 and gf.lapses == 1 and gf.due_at < datetime.now() + timedelta(days=1)
        attempts = db.scalars(select(ReviewAttempt).where(ReviewAttempt.conversation_id == cid)).all()
        assert sorted(a.verdict for a in attempts) == ["fail", "pass", "pass"] and {a.mode for a in attempts} == {"chat"}
    assert _gap(p)["mastery"] == "新场景用对"
    assert _gap(p)["reviews"][-1]["conversation_id"] == cid

    # 撤销这次记录：对话中的复习一起撤掉，进度恢复
    batch_id = client.get(f"/api/conversations/{cid}").json()["batches"][-1]["id"]
    assert client.post(f"/api/record-batches/{batch_id}/undo").status_code == 200
    with SessionLocal() as db:
        for gid in ids:
            g = db.get(Gap, gid)
            assert schedule.snapshot(g) == before[gid] and g.review_count == counts[gid]
        assert not db.scalars(select(ReviewAttempt).where(ReviewAttempt.conversation_id == cid)).all()


# ---------- 没人说话的录音 ----------

import random as _random  # noqa: E402


def test_speech_detection_levels(tmp_path):
    rng = _random.Random(1)
    noise = b"".join(rng.randint(-60, 60).to_bytes(2, "little", signed=True) for _ in range(16000))  # 安静房间的底噪
    for name, data, expect in (("silent", SILENT_WAV, False), ("noise", _wav16k(noise), False), ("speech", WAV, True)):
        path = tmp_path / f"{name}.wav"
        path.write_bytes(data)
        assert voice.has_speech(path) is expect, name
    assert voice.is_no_speech("[无语音]") and voice.is_no_speech(" ") and voice.is_no_speech("[听不清]")
    assert not voice.is_no_speech("I want [听不清] the bill")


def test_silent_recording_is_not_sent_to_model(monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (_ for _ in ()).throw(AssertionError("静音不该交给模型")))
    monkeypatch.setattr(llm, "stream", lambda *a, **k: (_ for _ in ()).throw(AssertionError("静音不该交给模型")))
    silent = {"audio": ("a.wav", SILENT_WAV, "audio/wav")}
    conv = new_conv("voice")
    for url in (f"/api/conversations/{conv}/voice/stream", f"/api/conversations/{conv}/messages/stream",
                f"/api/review/{_active_gap('silent check')}/answer"):
        r = client.post(url, files=silent)
        assert r.status_code == 400 and "没听到你说话" in r.json()["detail"], url
    assert client.get(f"/api/conversations/{conv}").json()["messages"] == []


def test_model_says_no_speech_drops_the_turn(monkeypatch):
    real = llm.complete
    monkeypatch.setattr(llm, "complete", lambda msgs, model=None: "[无语音]" if "转写" in str(msgs[0]["content"]) else real(msgs, model))
    audio = {"audio": ("a.wav", WAV, "audio/wav")}
    # 语音对话：不发 AI 的句子，不保存
    conv = new_conv("voice")
    ev = _events(client.post(f"/api/conversations/{conv}/voice/stream", files=audio))
    assert ev[-1]["type"] == "error" and "没听到" in ev[-1]["detail"]
    assert not any(e["type"] in ("sentence", "pcm", "done") for e in ev)
    # 语音输入（只有一段语音）：撤回这条消息，不回答
    ev = _events(client.post(f"/api/conversations/{conv}/messages/stream", files=audio))
    assert ev[-1]["type"] == "error" and not any(e["type"] in ("delta", "done") for e in ev)
    assert client.get(f"/api/conversations/{conv}").json()["messages"] == []
    # 同时打了字：照常回答
    ev = _events(client.post(f"/api/conversations/{conv}/messages/stream", data={"text": "看看这个"}, files=audio))
    assert ev[-1]["type"] == "done"


# ---------- 访问密码登录 ----------

from app import auth, config as _config  # noqa: E402


def test_access_password_sessions_logout_and_lockout(monkeypatch):
    monkeypatch.setattr(_config, "ACCESS_PASSWORD", "pw-for-test")
    monkeypatch.setattr(auth, "FAIL_DELAY", 0)
    auth._valid.clear()
    auth._fails.clear()
    a, b = TestClient(app), TestClient(app)
    # 没登录：接口 401，页面跳登录页，静态文件照常
    assert a.get("/api/status").status_code == 401
    assert a.get("/", follow_redirects=False).headers["location"] == "/login"
    assert a.get("/static/style.css").status_code == 200
    # 输错不给凭证；输对给一个随机凭证，两台设备各不相同
    r = a.post("/login", data={"password": "wrong"}, follow_redirects=False)
    assert r.headers["location"] == "/login?error=1" and auth.COOKIE not in r.cookies
    a.post("/login", data={"password": "pw-for-test"})
    b.post("/login", data={"password": "pw-for-test"})
    assert a.cookies[auth.COOKIE] != b.cookies[auth.COOKIE]
    r = a.get("/api/status")
    assert r.status_code == 200 and r.json()["auth"] is True
    assert r.headers["x-frame-options"] == "SAMEORIGIN" and r.headers["x-content-type-options"] == "nosniff"
    # 退出登录只影响自己
    token_a = a.cookies[auth.COOKIE]
    a.post("/api/logout")
    assert not auth.valid(token_a) and b.get("/api/status").status_code == 200
    # 退出所有设备
    a.post("/login", data={"password": "pw-for-test"})
    a.post("/api/logout?all_devices=true")
    assert b.get("/api/status").status_code == 401
    # 改了访问密码，以前的登录失效
    b.post("/login", data={"password": "pw-for-test"})
    monkeypatch.setattr(_config, "ACCESS_PASSWORD", "new-password")
    auth._valid.clear()
    assert b.get("/api/status").status_code == 401
    # 连续输错 5 次：锁定，这时输对了也进不去
    c = TestClient(app)
    for _ in range(auth.MAX_FAILS):
        c.post("/login", data={"password": "nope"})
    r = c.post("/login", data={"password": "new-password"}, follow_redirects=False)
    assert r.headers["location"].startswith("/login?locked=") and auth.COOKIE not in r.cookies
    auth._fails.clear()
    assert c.post("/login", data={"password": "new-password"}, follow_redirects=False).headers["location"] == "/"


# ---------- 新对话发了消息才算数 ----------

from app import manage  # noqa: E402


def test_empty_conversations_hidden_and_cleaned_up():
    empty = new_conv()
    mid = client.post("/api/materials", data={"title": "只附了资料", "text": SRT}).json()["id"]
    only_material = client.post("/api/conversations", json={"material_id": mid}).json()["id"]
    talked = new_conv()
    ask(talked, "hello there")
    ids = [c["id"] for c in client.get("/api/conversations").json()]
    assert talked in ids and empty not in ids and only_material not in ids
    # 刚开的先留着（可能正在用），放久了的启动时清掉
    with SessionLocal() as db:
        assert manage.remove_empty_conversations(db) == 0 or db.get(Conversation, empty) is not None
        for cid in (empty, only_material):
            db.get(Conversation, cid).created_at = datetime(2000, 1, 1)
        db.commit()
        manage.remove_empty_conversations(db)
        assert db.get(Conversation, empty) is None and db.get(Conversation, only_material) is None
        assert db.get(Conversation, talked) is not None


def test_overview_counts_due_reviews():
    due = client.get("/api/overview").json()["due"]
    _make_gap("overview check")  # 很久以前就到期的一条
    assert client.get("/api/overview").json()["due"] == due + 1


from app.models import Material  # noqa: E402


def test_recent_videos_list_and_iris_sees_summaries():
    from app import main
    with SessionLocal() as db:
        m = Material(title="坚持这样练英语听力", kind="audio", status="ready", source_note="",
                     notes={"summary": "讲六级翻译里长句怎么拆分"}, listen={"duration": 600, "sentences": []})
        db.add(m)
        db.commit()
        mid = m.id
    items = client.get("/api/listen/recent").json()
    hit = next(v for v in items if v["id"] == mid)
    assert hit["today"] and hit["duration"] == 600 and "六级翻译" in hit["summary"]
    conv = client.post("/api/conversations").json()
    with SessionLocal() as db:
        system = main._chat_history(db.get(Conversation, conv["id"]))[0]["content"]
    assert f"编号 {mid}《坚持这样练英语听力》" in system and "讲的是：讲六级翻译里长句怎么拆分" in system
    # Iris 说了“打开了”却没写暗号：按用户说的主题找到这个视频，补上
    with SessionLocal() as db:
        fixed = main._listen_fixup("把讲长句拆分的那个视频打开", "好，打开了。", None, db)
        assert fixed.startswith(f"[打开视频:{mid}]")
        assert main._listen_fixup("打开那个讲做饭的视频", "好，打开了。", None, db) == "好，打开了。"  # 对不上就不猜


def test_login_is_remembered_and_renewed_on_use(monkeypatch):
    """登录一次一直记住：凭证一年有效，用着就续期；打开首页时浏览器里的凭证也续上。"""
    from app.models import AuthSession
    monkeypatch.setattr(_config, "ACCESS_PASSWORD", "pw-remember")
    auth._valid.clear()
    c = TestClient(app)
    c.post("/login", data={"password": "pw-remember"})
    token = c.cookies[auth.COOKIE]
    with SessionLocal() as db:  # 假装已经用了快一年：只剩 3 天
        s = db.query(AuthSession).filter(AuthSession.token_hash == auth._hash(token)).first()
        s.expires_at = datetime.now() + timedelta(days=3)
        db.commit()
    auth._valid.clear()
    r = c.get("/")
    assert r.status_code == 200 and f"Max-Age={auth.SESSION_DAYS * 24 * 3600}" in r.headers.get("set-cookie", "")
    with SessionLocal() as db:
        s = db.query(AuthSession).filter(AuthSession.token_hash == auth._hash(token)).first()
        assert s.expires_at > datetime.now() + timedelta(days=auth.SESSION_DAYS - 2)
