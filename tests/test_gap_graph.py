from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db import Base
from app.gap_graph import graph_for
from app.models import Gap, GapCard, Unit


def test_graph_is_account_scoped_and_keeps_old_cards():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        def add(label, ignore=False, role=None):
            unit = Unit(unit_type="word", key=label, display=label, ignored=ignore)
            g = Gap(unit=unit, gap_type="看不懂", category="单词")
            if role:
                g.card = GapCard(title=label, role=role, category="单词", leaf="意义 / 词义 / 生词",
                                 episode={"day": "2026-11-12", "index": 2})
            db.add(g)
            db.flush()
            return f"gap:{g.id}"
        main = add("interim CEO 的 interim 是什么意思？", role="main")
        side = add("CEO", role="side")
        old = add("legacy")
        ignored = add("hidden", True)
        result = graph_for(db)
        assert result == graph_for(db)
        nodes = {n["id"]: n for n in result["nodes"]}
        assert len(nodes) == len(result["nodes"]) and ignored not in nodes
        assert nodes["root"]["count"] == 3 and nodes["单词/意义/词义/生词"]["count"] == 2
        assert nodes[old]["leaf"] == "单词/未归类" and nodes[main]["short"] == "interim"
        assert sum(n["kind"] == "leaf" for n in nodes.values()) == 321
        assert {"source": main, "target": side, "kind": "same_episode"} in result["edges"]
        assert all(e["source"] in nodes and e["target"] in nodes for e in result["edges"])
