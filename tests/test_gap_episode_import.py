from datetime import datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app import gap_tree, models
from app.db import Base
from app.gap_episode_import import save_report
from app.serializers import gap_out


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def _messages(db):
    conv = models.Conversation()
    db.add(conv)
    db.flush()
    rows = [("user", "interim 什么意思", 10), ("assistant", "临时的", 11), ("user", "a doctor dissertation", 12)]
    out = []
    for role, text, minute in rows:
        msg = models.Message(conversation_id=conv.id, role=role, text=text, created_at=datetime(2026, 11, 14, 10, minute))
        db.add(msg)
        out.append(msg)
    db.flush()
    return out


def _report(ask, wrong):
    return {"day": "2026-11-14", "status": "complete", "dropped": [], "episodes": [{
        "intent": "看懂新闻", "message_ids": [ask.id], "cards": [
            {"role": "main", "question": "interim CEO 的 interim 是什么意思？", "answer": "临时的、代理的。",
             "category": "单词", "leaf": "意义 / 词义 / 生词", "direction": "英→中", "source_ids": [ask.id], "fix": ""},
            {"role": "error", "question": "「博士的」用 doctor 还是 doctoral？", "answer": "doctoral。",
             "category": "单词", "leaf": "形式 / 构词 / 词缀派生", "direction": "中→英", "source_ids": [wrong.id], "fix": ""},
            {"role": "side", "question": "不在树上的卡", "answer": "x", "category": "单词", "leaf": "不存在",
             "direction": "英→中", "source_ids": [ask.id], "fix": ""}]}]}


def test_tree_has_six_categories_and_known_leaves():
    assert gap_tree.categories() == ("单词", "表达", "语法", "语音", "语篇", "语用")
    assert gap_tree.is_leaf("单词", "意义 / 词义 / 生词")
    assert gap_tree.directions("语音") == ("听", "说")


def test_report_cards_land_on_the_tree_and_rerun_is_idempotent(db):
    ask, _, wrong = _messages(db)
    stats = save_report(db, _report(ask, wrong))
    assert stats == {"cards": 3, "created": 2, "merged": 0, "skipped": 1}
    gaps = db.scalars(select(models.Gap).order_by(models.Gap.id)).all()
    first = gap_out(gaps[0])
    assert first["card"]["leaf"] == "意义 / 词义 / 生词" and first["card"]["direction"] == "英→中"
    assert first["card"]["content"] == "临时的、代理的。" and first["card"]["episode"]["intent"] == "看懂新闻"
    assert gaps[1].label == "说错" and gaps[1].card.role == "error"
    assert save_report(db, _report(ask, wrong))["reused"] is True


def test_same_card_on_a_later_day_is_merged(db):
    ask, _, wrong = _messages(db)
    save_report(db, _report(ask, wrong))
    later = models.Message(conversation_id=ask.conversation_id, role="user", text="interim 又忘了",
                           created_at=datetime(2026, 11, 15, 9))
    db.add(later)
    db.flush()
    report = _report(ask, wrong)
    report["day"] = "2026-11-15"
    report["episodes"][0]["cards"] = [dict(report["episodes"][0]["cards"][0], source_ids=[later.id])]
    assert save_report(db, report)["merged"] == 1
    gap = db.scalars(select(models.Gap)).first()
    assert [ref["message_id"] for ref in gap.card.sources] == [later.id, ask.id]
    assert len(gap.encounters) == 2
