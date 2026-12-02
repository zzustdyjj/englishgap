"""Account-scoped cards for the date-grouped review page."""

import os
from datetime import timedelta, timezone

from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import markers, taxonomy
from ..db import get_db
from ..models import Gap, Message, ReviewLog, ReviewProgress, Unit
from ..night_gap_scope import account_name
from ..serializers import _card_refs, _gap_card_out, _image_url

router = APIRouter()
CHINA = timezone(timedelta(hours=8))


def _day(timestamp):
    if timestamp.tzinfo:
        timestamp = timestamp.astimezone(CHINA)
    return timestamp.date().isoformat()


def _aliases(account):
    if account != "first001":
        return {}
    pairs = {}
    for entry in os.getenv("FIRST001_GROUPED_REVIEW_ALIASES", "").split(","):
        duplicate, _, primary = entry.partition(":")
        if duplicate.isascii() and duplicate.isdigit() and primary.isascii() and primary.isdigit():
            duplicate, primary = int(duplicate), int(primary)
            if duplicate != primary:
                pairs[duplicate] = primary
    return {duplicate: primary for duplicate, primary in pairs.items() if primary not in pairs}


@router.get("/api/review/grouped")
def grouped_cards(response: Response, db: Session = Depends(get_db)):
    account = account_name()
    if account is None:
        raise HTTPException(404, "复习入口未开放")
    response.headers["Cache-Control"] = "private, no-store"
    gaps = db.scalars(select(Gap).join(Unit).where(Unit.ignored.is_(False)).options(
        selectinload(Gap.unit), selectinload(Gap.card), selectinload(Gap.encounters))).all()
    source_ids = {ref["message_id"] for gap in gaps if gap.card for ref in _card_refs(gap.card.sources)}
    sources, texts, convs = {}, {}, {}
    ids = sorted(source_ids)
    for offset in range(0, len(ids), 400):
        query = select(Message.id, Message.revision, Message.created_at, Message.text, Message.conversation_id).where(
            Message.id.in_(ids[offset:offset + 400]), Message.role == "user", Message.deleted_at.is_(None))
        for row in db.execute(query):
            sources[(row.id, row.revision)] = _day(row.created_at)
            texts[row.id] = markers.strip(row.text or "").strip()
            convs[row.id] = row.conversation_id

    cards = {}
    for gap in gaps:
        category = gap.category or taxonomy.guess_category(gap.unit.unit_type, gap.gap_type)
        content = _gap_card_out(gap, category)
        question = markers.strip(gap.recall_question or content["title"] or "").strip()
        answer = markers.strip(content["content"] or "").strip()
        listening = content["category"] == "听力"
        clip = next((_image_url(e.clip_path) for e in reversed(gap.encounters) if e.clip_path), None) if listening else None
        if not question or not answer or (listening and not clip):
            continue
        dates = [_day(gap.created_at), *(_day(e.created_at) for e in gap.encounters)]
        for ref in _card_refs(gap.card.sources if gap.card else []):
            if seen := sources.get((ref["message_id"], ref["revision"])):
                dates.append(seen)
        prior = None
        if gap.review_count and gap.last_reviewed_at and gap.due_at:
            prior = {"last": _day(gap.last_reviewed_at), "due": _day(gap.due_at), "stable": gap.status == "solved"}
        # 当时你问的那几句原话（帮你想起当时在干嘛），最多两句
        refs = _card_refs(gap.card.sources if gap.card else [])
        asked = [texts[ref["message_id"]][:160] for ref in refs if texts.get(ref["message_id"])][:2]
        # 回到当时的对话：第一句还在的原话（复习页拿它去取前后文，也能跳回原对话的这个位置）
        first = min((ref["message_id"] for ref in refs if ref["message_id"] in convs), default=None)
        src = {"conv": convs[first], "msg": first} if first else None
        cards[gap.id] = {"id": gap.id, "asked": asked, "src": src, "solved": gap.status == "solved", "learnedOn": content.get("episode", {}).get("day") or min(dates),
                         "reviewReady": True, "reviewPrompt": question, "answer": answer, "images": content["images"],
                         "audio": clip, "priorReview": prior, "reviewCount": gap.review_count or 0, "category": content["category"],
                         "leaf": content.get("leaf", ""), "direction": content.get("direction", ""),
                         "role": content.get("role", ""), "episode": content.get("episode", {})}

    for duplicate, primary in _aliases(account).items():
        if duplicate not in cards or primary not in cards:
            continue
        extra, main = cards[duplicate], cards[primary]
        extra["reviewDuplicateOf"] = primary
        main["learnedOn"] = min(main["learnedOn"], extra["learnedOn"])
        if main["reviewPrompt"][-1] not in "？?" and extra["reviewPrompt"][-1] in "？?":
            main["reviewPrompt"] = extra["reviewPrompt"]
        if extra["priorReview"] and (not main["priorReview"] or extra["priorReview"]["last"] > main["priorReview"]["last"]):
            main["priorReview"] = extra["priorReview"]
    return {"account": account, "cards": list(cards.values())}


CONTEXT_BEFORE, CONTEXT_AFTER = 6, 6


@router.get("/api/review/context/{gap_id}")
def review_context(gap_id: int, response: Response, db: Session = Depends(get_db)):
    """复习卡「当时的对话」：这张卡的出处前后几轮原话（只读）。focus 是当时问的那几句。"""
    if account_name() is None:
        raise HTTPException(404, "复习入口未开放")
    response.headers["Cache-Control"] = "private, no-store"
    gap = db.get(Gap, gap_id)
    if gap is None or gap.card is None:
        raise HTTPException(404, "没有这张卡")
    ids = [ref["message_id"] for ref in _card_refs(gap.card.sources)]
    found = db.execute(select(Message.id, Message.conversation_id).where(
        Message.id.in_(ids or [0]), Message.role == "user", Message.deleted_at.is_(None))).all()
    if not found:
        raise HTTPException(404, "当时的对话已不在")
    conv = min(found).conversation_id
    focus = sorted(row.id for row in found if row.conversation_id == conv)
    rows = db.scalars(select(Message).where(Message.conversation_id == conv, Message.role.in_(("user", "assistant")),
                                            Message.deleted_at.is_(None)).order_by(Message.id)).all()
    at = [i for i, m in enumerate(rows) if m.id in focus]
    lo, hi = max(0, at[0] - CONTEXT_BEFORE), min(len(rows), at[-1] + 1 + CONTEXT_AFTER)
    out = []
    for m in rows[lo:hi]:
        text = markers.split_extra(markers.strip(m.text or ""))[0] if m.role == "assistant" else markers.strip(m.text or "")
        if not text and not m.images:
            continue
        out.append({"id": m.id, "role": m.role, "text": text[:600], "images": [_image_url(p) for p in (m.images or [])][:3],
                    "voice": bool(m.audio_path), "time": m.created_at.strftime("%H:%M")})
    return {"conv": conv, "day": _day(rows[at[0]].created_at), "focus": focus,
            "more_before": lo > 0, "more_after": hi < len(rows), "messages": out}


@router.get("/api/review/progress")
def review_progress(response: Response, db: Session = Depends(get_db)):
    if account_name() is None:
        raise HTTPException(404, "复习入口未开放")
    response.headers["Cache-Control"] = "private, no-store"
    row = db.get(ReviewProgress, 1)
    return {"progress": row.data if row else None}


@router.put("/api/review/progress")
def save_review_progress(progress: dict = Body(..., embed=True), db: Session = Depends(get_db)):
    if account_name() is None:
        raise HTTPException(404, "复习入口未开放")
    if progress.get("version") not in (2, 3) or len(str(progress)) > 2_000_000:
        raise HTTPException(400, "复习进度格式不对")
    row = db.get(ReviewProgress, 1)
    if row is None:
        db.add(ReviewProgress(id=1, data=progress, updated_at=datetime.now()))
    else:
        row.data, row.updated_at = progress, datetime.now()
    db.commit()
    return {"ok": True}


@router.post("/api/review/log")
def log_review(entry: dict = Body(..., embed=True), db: Session = Depends(get_db)):
    """Append one review outcome (see ReviewLog). Graduating a card also marks its GAP as solved."""
    if account_name() is None:
        raise HTTPException(404, "复习入口未开放")
    gap = db.get(Gap, int(entry.get("id", 0)))
    if gap is None or entry.get("rating") not in ("ok", "again", "grad"):
        raise HTTPException(400, "复习记录格式不对")
    num = lambda key: entry[key] if isinstance(entry.get(key), int) else None
    db.add(ReviewLog(gap_id=gap.id, kind=str(entry.get("kind", ""))[:10], rating=entry["rating"],
                     level_before=num("levelBefore"), level_after=num("levelAfter"), elapsed_days=num("elapsedDays"),
                     due_after=(entry.get("due") or None) and str(entry["due"])[:10]))
    if entry["rating"] == "grad" and gap.status != "solved":
        gap.status = "solved"
    db.commit()
    return {"ok": True}
