"""本地测试库：两天的会话，各带一些 GAP（遭遇连到那天的会话），再加一天整理失败的。"""
import os, random, sys
from pathlib import Path
from datetime import datetime, timedelta
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
from app.db import SessionLocal, init_db
from app.models import Conversation, Encounter, Gap, Message, RecordBatch, Unit
init_db()
cats = [("单词", "word"), ("表达", "chunk"), ("语法", "grammar"), ("听力", "expression"), ("语用", "expression")]
today = datetime.now()
with SessionLocal() as db:
    if db.query(Gap).count():
        print("already"); sys.exit()
    for back, n, status in ((1, 18, ""), (2, 9, ""), (3, 0, "failed")):
        day = (today - timedelta(days=back, hours=4)).date().isoformat()
        c = Conversation(title=f"{day} 的对话", source="voice", day=day, organize_status=status,
                         organize_error="模型调用失败" if status else None)
        db.add(c); db.flush()
        b = RecordBatch(conversation_id=c.id); db.add(b); db.flush()
        db.add(Message(conversation_id=c.id, role="user", text="hi", record_batch_id=None if status else b.id))
        for i in range(n):
            cat, ut = random.choice(cats)
            u = Unit(unit_type=ut, key=f"d{back}w{i}", display=f"word {back}-{i}"); db.add(u); db.flush()
            g = Gap(unit_id=u.id, gap_type="看不懂", category=cat, label="不懂", skills=["说"], recall_question="?", answer="",
                    status="active", due_at=today + timedelta(days=2), stability=random.uniform(1, 9))
            db.add(g); db.flush()
            db.add(Encounter(gap_id=g.id, conversation_id=c.id, record_batch_id=b.id))
    for i in range(30):  # 更早的，不在这几天
        cat, ut = random.choice(cats)
        u = Unit(unit_type=ut, key=f"old{i}", display=f"old {i}"); db.add(u); db.flush()
        db.add(Gap(unit_id=u.id, gap_type="看不懂", category=cat, label="不懂", skills=["说"], recall_question="?", answer="",
                   status=random.choice(["active", "solved"]), stability=random.uniform(1, 20)))
    db.commit()
    print("gaps", db.query(Gap).count())
