"""Import a nightly v3 report (episodes of cards on the GAP tree) into the account's GAP library.

Each card becomes one Gap with a GapCard that records its leaf on the tree, its direction, its role in
the episode (main / side / error) and the episode itself. A card whose category, leaf and question
match a v3 card already in the library is merged into it as a new encounter instead.
"""

import hashlib
import json
import re
import unicodedata
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from . import gap_tree, taxonomy
from .gap_card_import import GapAgentDay, window
from .models import Encounter, Gap, GapCard, Message, Unit

KEY_PREFIX = "night-v3:"
# Direction -> the older five-way label the rest of the app still reads.
LABEL = {"英→中": "不懂", "中→英": "说不出", "不地道": "不地道", "不得体": "不地道", "听": "不懂", "说": "说错"}
UNIT_TYPE = {"单词": "word", "表达": "chunk", "语法": "grammar", "语音": "pronunciation", "语篇": "expression",
             "语用": "expression"}


def _norm(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text or "").casefold()))


def snapshot_of(report):
    body = json.dumps(report["episodes"], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def label_of(card):
    return "说错" if card["role"] == "error" else LABEL.get(card["direction"], "不懂")


def gap_type_of(card):
    if card["category"] == "语音" and card["direction"] == "听":
        return "听不出"
    return taxonomy.gap_type_of(card["category"], label_of(card))


def save_report(db, report):
    """Write one day's cards. The caller owns commit and rollback."""
    day = report["day"]
    snapshot = snapshot_of(report)
    receipt = db.get(GapAgentDay, day)
    if receipt and receipt.snapshot == snapshot:
        return {**receipt.stats, "reused": True}
    start, end = window(day)
    messages = {m.id: m for m in db.scalars(select(Message).where(
        Message.created_at >= start, Message.created_at < end, Message.deleted_at.is_(None)))}
    existing = {}
    for gap in db.scalars(select(Gap).join(Unit).where(Unit.key.startswith(KEY_PREFIX)).options(
            selectinload(Gap.card), selectinload(Gap.unit), selectinload(Gap.encounters))):
        existing[gap.unit.key] = gap
    stats = Counter(cards=0, created=0, merged=0, skipped=0)
    for index, episode in enumerate(report["episodes"], 1):
        for card in episode["cards"]:
            stats["cards"] += 1
            ids = [mid for mid in card["source_ids"] if mid in messages and messages[mid].role == "user"]
            if not ids or not gap_tree.is_leaf(card["category"], card["leaf"]):
                stats["skipped"] += 1
                continue
            identity = "\0".join((card["category"], card["leaf"], _norm(card["question"])))
            key = KEY_PREFIX + hashlib.sha256(identity.encode("utf-8")).hexdigest()
            sources = [{"message_id": mid, "revision": messages[mid].revision} for mid in dict.fromkeys(ids)]
            meta = {"day": day, "index": index, "intent": episode["intent"], "fix": card.get("fix", "")}
            gap = existing.get(key)
            if gap is None:
                unit = Unit(key=key, unit_type=UNIT_TYPE.get(card["category"], "expression"),
                            display=card["question"][:300])
                gap = Gap(unit=unit, category=card["category"], label=label_of(card), gap_type=gap_type_of(card),
                          skills=["听"] if card["direction"] == "听" else ["说"], recall_question=card["question"],
                          answer=card["answer"], created_at=min(messages[mid].created_at for mid in ids))
                gap.card = GapCard(title=card["question"], category=card["category"], subtype=card["leaf"],
                                   sources=sources, answer_refs=[], leaf=card["leaf"], direction=card["direction"],
                                   role=card["role"], episode=meta)
                db.add(gap)
                existing[key] = gap
                stats["created"] += 1
            else:
                known = {ref["message_id"] for ref in gap.card.sources or []}
                gap.card.sources = sources + [ref for ref in gap.card.sources or [] if ref["message_id"] not in
                                              {s["message_id"] for s in sources}]
                ids = [mid for mid in ids if mid not in known]
                if gap.card.content_override is None:
                    gap.answer = card["answer"]
                stats["merged"] += 1
            for mid in ids:
                src = messages[mid]
                gap.encounters.append(Encounter(
                    conversation_id=src.conversation_id, question=src.text, image_path=src.image_path,
                    audio_path=src.audio_path if card["category"] == "语音" else None, evidence_kind=card["role"],
                    scene=episode["intent"], clarified=card["answer"], source_records={str(mid): {"question": src.text}},
                    created_at=src.created_at))
    stats = dict(stats)
    if receipt:
        receipt.snapshot, receipt.stats = snapshot, stats
    else:
        db.add(GapAgentDay(day=day, snapshot=snapshot, stats=stats))
    db.flush()
    return stats
