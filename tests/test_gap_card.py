from datetime import datetime

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app import accounts, config, night_gap_job
from app.db import Base, SessionLocal, init_db
from app.gap_card_import import save_day
from app.serializers import gap_out
from app.tenant import scope


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def _gap(db):
    unit = models.Unit(unit_type="word", key="penny", display="penny")
    gap = models.Gap(unit=unit, gap_type="看不懂", category="单词", answer="旧版答案")
    db.add(gap)
    db.flush()
    return gap


def _conversation(db):
    conv = models.Conversation()
    db.add(conv)
    db.flush()
    return conv


def _message(db, conv, role="user", **kwargs):
    msg = models.Message(conversation_id=conv.id, role=role, **kwargs)
    db.add(msg)
    db.flush()
    return msg


def _ref(msg):
    return {"message_id": msg.id, "revision": msg.revision}


def test_nightly_developer_pair_is_scoped_and_cheng_starts_on_enrollment_day(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'STORAGE_ROOT', tmp_path)
    monkeypatch.setattr(config, 'ACCOUNTS_ENABLED', True)
    monkeypatch.setenv('ENGLISHGAP_CHANNEL', 'first001')
    monkeypatch.setenv('ENGLISHGAP_NIGHT_REPORT_ROOT', str(tmp_path / 'night-reports'))
    monkeypatch.setenv('ENGLISHGAP_NIGHT_CHENG_FROM', '2026-11-15')
    accounts.initialize()
    cheng, mma = 'c' * 32, 'd' * 32
    with accounts.database() as db:
        db.executemany('INSERT INTO users(id, username, created_at) VALUES (?, ?, 0)', [(cheng, 'cheng'), (mma, 'mma')])
    with scope(cheng):
        assert night_gap_job.enabled()
        assert not night_gap_job.covers('2026-11-14')
        assert night_gap_job.covers('2026-11-15')
        monkeypatch.setenv('ENGLISHGAP_NIGHT_ACCOUNT_ID', cheng)
        from app.night_gap_scope import worker_settings
        assert worker_settings() == ('cheng', tmp_path / 'users' / cheng, tmp_path / 'night-reports' / 'cheng')
    with scope('owner'):
        assert night_gap_job.covers('2026-11-14')
    with scope(mma):
        assert not night_gap_job.enabled()
    monkeypatch.setenv('ENGLISHGAP_NIGHT_ACCOUNT_ID', mma)
    with pytest.raises(ValueError, match='night GAP'):
        worker_settings()

    from app import tenant
    started = {}

    def thread(*, target, args, **kwargs):
        started[args[0]] = tenant.owner()
        return type('MockThread', (), {'start': lambda self: None})()

    monkeypatch.setattr(tenant, 'Thread', thread)
    night_gap_job.start()
    assert started == {'first001': 'owner', 'cheng': cheng}

    with scope(cheng):
        init_db()
        with SessionLocal() as db:
            conv = _conversation(db)
            at = datetime(2026, 11, 15, 12)
            question = _message(db, conv, text='penny 是什么意思？', created_at=at)
            reply = _message(db, conv, role='assistant', text='一便士。', created_at=at)
            item = {'title': 'penny 的含义', 'category': '单词', 'subtype': '词义理解',
                    'evidence_ids': [question.id], 'answer_refs': [{'message_id': reply.id, 'paragraphs': [1]}],
                    'content': [{'message_id': reply.id, 'text': '一便士。'}]}
            assert save_day(db, '2026-11-15', 'a' * 64, [item])['created'] == 1
            db.commit()
    with scope('owner'):
        init_db()
        with SessionLocal() as db:
            assert db.query(models.GapCard).count() == 0
            assert not night_gap_job.admitted(db, '2026-11-15')


def test_night_import_matches_an_old_gap_without_resetting_reviews_and_reuses_receipt(db):
    gap = _gap(db)
    conv = _conversation(db)
    at = datetime(2026, 11, 14, 12)
    question = _message(db, conv, text="penny 是什么意思？", created_at=at)
    reply = _message(db, conv, role="assistant", text="一便士。\n\n其他内容。", created_at=at)
    gap.encounters.append(models.Encounter(conversation_id=conv.id, question="penny 的含义"))
    gap.review_count, gap.status, gap.due_at = 3, 'active', at
    item = {"title": "penny 在这句话里的意思", "category": "单词", "subtype": "词义理解",
            "evidence_ids": [question.id], "answer_refs": [{"message_id": reply.id, "paragraphs": [1]}],
            "content": [{"message_id": reply.id, "text": "一便士。"}]}
    with scope('owner'):
        result = save_day(db, '2026-11-14', 'a' * 64, [item])
        assert result['matched'] == 1 and result['created'] == 0
        assert save_day(db, '2026-11-14', 'a' * 64, [item])['reused']
    assert (gap.review_count, gap.status, gap.due_at) == (3, 'active', at)
    assert gap_out(gap)['card']['content'] == '一便士。'


def test_night_import_reuses_legacy_prefixed_source_across_categories(db):
    conv = _conversation(db)
    at = datetime(2026, 11, 14, 22)
    question = _message(db, conv, text="你知道有款游戏叫俄罗斯方块吗？", created_at=at)
    reply = _message(db, conv, role="assistant", text="这个游戏叫 Tetris。", created_at=at)
    old = models.Gap(unit=models.Unit(unit_type="expression", key="tetris", display="Tetris"),
                     gap_type="不会用", category="表达", answer="Tetris")
    old.encounters.append(models.Encounter(conversation_id=conv.id,
                                            question=f"想表达：{question.text}"))
    db.add(old)
    item = {"title": "俄罗斯方块的英文名 Tetris", "category": "单词", "subtype": "词义理解",
            "evidence_ids": [question.id], "answer_refs": [{"message_id": reply.id, "paragraphs": [1]}],
            "content": [{"message_id": reply.id, "text": reply.text}]}
    with scope('owner'):
        result = save_day(db, '2026-11-14', 'b' * 64, [item])
    assert result['matched'] == 1 and result['created'] == 0
    assert old.card.sources == [_ref(question)]


def test_grouped_review_aliases_preserve_exact_source_day_and_are_owner_only(db, monkeypatch):
    from app.api.grouped_review import grouped_cards

    legacy = _gap(db)
    legacy.created_at = datetime(2026, 11, 15, 11)
    legacy.recall_question = "penny 是什么意思？"
    conv = _conversation(db)
    at = datetime(2026, 11, 14, 22)
    source = _message(db, conv, text="penny 是什么意思？", created_at=at)
    reply = _message(db, conv, role="assistant", text="一便士。", created_at=at)
    refined = models.Gap(unit=models.Unit(unit_type="word", key="penny-refined", display="penny 的含义"),
                         gap_type="看不懂", category="单词", recall_question="penny 的含义",
                         created_at=legacy.created_at, card=models.GapCard(title="penny 的含义", category="单词",
                             sources=[_ref(source)], answer_refs=[{**_ref(reply), "paragraphs": [1]}]))
    db.add(refined)
    db.flush()
    monkeypatch.setenv("FIRST001_GROUPED_REVIEW_ALIASES", f"{legacy.id}:{refined.id}")
    with scope('owner'):
        response = Response()
        payload = grouped_cards(response, db)
        assert response.headers["Cache-Control"] == "private, no-store"
    assert payload["account"] == "first001"
    cards = {card["id"]: card for card in payload["cards"]}
    assert cards[legacy.id]["reviewDuplicateOf"] == refined.id
    assert cards[refined.id]["learnedOn"] == "2026-11-14"
    assert cards[refined.id]["reviewPrompt"] == "penny 是什么意思？"
    assert cards[refined.id]["answer"] == "一便士。"
    with scope('a' * 32), pytest.raises(HTTPException) as denied:
        grouped_cards(Response(), db)
    assert denied.value.status_code == 404


def test_night_import_rejects_foreign_quotes_and_other_accounts(db):
    conv = _conversation(db)
    at = datetime(2026, 11, 14, 12)
    question = _message(db, conv, text="penny 是什么意思？", created_at=at)
    reply = _message(db, _conversation(db), role="assistant", text="引用。", created_at=at)
    item = {"title": "penny 的意思", "category": "单词", "subtype": "词义理解",
            "evidence_ids": [question.id], "answer_refs": [{"message_id": reply.id, "paragraphs": [1]}],
            "content": [{"message_id": reply.id, "text": "引用。"}]}
    with scope('a' * 32), pytest.raises(ValueError, match='first001'):
        save_day(db, '2026-11-14', 'b' * 64, [item])
    with scope('owner'):
        result = save_day(db, '2026-11-14', 'b' * 64, [item])
    assert result['invalid'] == 1 and result['created'] == 0


def test_legacy_card_links_to_known_live_conversation_without_guessing_message(db):
    gap = _gap(db)
    conv = _conversation(db)
    _message(db, conv, text="无从核实是哪一句")
    gap.encounters.append(models.Encounter(conversation_id=conv.id, image_path="legacy.png"))
    db.flush()

    assert gap_out(gap)["card"] == {
        "title": "penny",
        "content": "旧版答案",
        "images": ["/uploads/legacy.png"],
        "conversation_id": conv.id,
        "message_id": None,
        "category": "单词",
        "subtype": "",
    }


def test_legacy_card_uses_verified_image_bearing_source(db):
    gap = _gap(db)
    first, latest, unrelated = (_conversation(db) for _ in range(3))
    eligible = _message(db, first, image_path="one.png", more_images=["two.png"])
    text_only = _message(db, latest)
    wrong_conversation = _message(db, unrelated, image_path="wrong.png")
    wrong_role = _message(db, latest, role="assistant", image_path="assistant.png")
    deleted = _message(db, latest, deleted_at=datetime.now(), image_path="deleted.png")
    gap.encounters.extend([
        models.Encounter(conversation_id=first.id, source_records={str(eligible.id): {}}),
        models.Encounter(conversation_id=latest.id, source_records={
            str(text_only.id): {}, str(wrong_conversation.id): {},
            str(wrong_role.id): {}, str(deleted.id): {}, "legacy": {},
        }),
    ])
    db.flush()

    card = gap_out(gap)["card"]
    assert (card["conversation_id"], card["message_id"]) == (first.id, eligible.id)
    assert card["images"] == ["/uploads/one.png", "/uploads/two.png"]


def test_imported_card_reads_only_selected_live_answer_paragraphs(db):
    gap = _gap(db)
    first, second, unrelated = (_conversation(db) for _ in range(3))
    text_only = _message(db, first)
    images = _message(db, second, image_path="evidence.png", more_images=["another.png"])
    answer = _message(db, first, role="assistant", text="[复习:42] 第一段\n \t\n第二段\n\n 第三段")
    nearby = _message(db, unrelated, role="assistant", text="其他对话")
    deleted = _message(db, second, role="assistant", text="垃圾箱", deleted_at=datetime.now())
    changed = _message(db, second, role="assistant", text="重写后的回答", revision=1)
    gap.card = models.GapCard(
        title="新卡片", category="表达", subtype="常用搭配",
        sources=[_ref(text_only), _ref(images)],
        answer_refs=[
            {**_ref(answer), "paragraphs": [1, 3, 999, 0]},
            {**_ref(nearby), "paragraphs": [1]},
            {**_ref(deleted), "paragraphs": [1]},
            {**_ref(changed), "revision": 0, "paragraphs": [1]},
            {**_ref(text_only), "paragraphs": [1]},
        ],
    )
    db.flush()

    result = gap_out(gap)
    assert result["category"] == "单词"
    assert result["card"] == {
        "title": "新卡片",
        "content": "第一段\n\n 第三段",
        "images": ["/uploads/evidence.png", "/uploads/another.png"],
        "conversation_id": second.id,
        "message_id": images.id,
        "category": "表达",
        "subtype": "常用搭配",
    }

    text_only.deleted_at = datetime.now()
    images.revision += 1
    db.flush()
    card = gap_out(gap)["card"]
    assert (card["content"], card["images"], card["conversation_id"], card["message_id"]) == ("", [], None, None)


def test_imported_card_with_no_citations_stays_blank(db):
    gap = _gap(db)
    gap.card = models.GapCard(title="没找到可引用段落")
    db.flush()
    assert gap_out(gap)["card"]["content"] == ""


def test_manual_legacy_card_keeps_original_context_when_display_is_edited(db):
    gap = _gap(db)
    conv = _conversation(db)
    original = _message(db, conv, image_path="original.png")
    gap.encounters.append(models.Encounter(conversation_id=conv.id, source_records={str(original.id): {}}))
    gap.card = models.GapCard(title=gap.unit.display, title_override="编辑后的题目")
    db.flush()

    card = gap_out(gap)["card"]
    assert card["title"] == "编辑后的题目"
    assert card["content"] == "旧版答案"
    assert card["message_id"] == original.id
    assert card["images"] == ["/uploads/original.png"]

    gap.card.content_override = ""
    db.flush()
    assert gap_out(gap)["card"]["content"] == ""


def test_editing_imported_title_cannot_restore_invalidated_source_text(db):
    gap = _gap(db)
    conv = _conversation(db)
    original = _message(db, conv, image_path="old.png", revision=1)
    answer = _message(db, conv, role="assistant", text="不应显示这段回答")
    gap.card = models.GapCard(
        title="原标题", title_override="明确编辑的标题",
        sources=[{**_ref(original), "revision": 0}],
        answer_refs=[{**_ref(answer), "paragraphs": [1]}],
    )
    db.flush()

    card = gap_out(gap)["card"]
    assert (card["title"], card["content"], card["images"]) == ("明确编辑的标题", "", [])


def test_deleting_unloaded_gap_removes_card(db):
    gap = _gap(db)
    gap.card = models.GapCard(title="随 GAP 删除")
    db.commit()
    gap_id = gap.id
    db.expunge_all()
    db.delete(db.get(models.Gap, gap_id))
    db.commit()
    assert db.get(models.GapCard, gap_id) is None
