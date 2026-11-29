"""学习数据的响应表示；不提交事务、不修改实体。"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from . import markers, materials, schedule, taxonomy
from .models import Conversation, Encounter, Gap, GapCard, Message, ReviewAttempt, Unit


# ---------- 序列化 ----------

def _image_url(path: str | None) -> str | None:
    return f"/uploads/{path}" if path else None


def message_out(m: Message) -> dict:
    from .learning_notes import display_note
    note=display_note(object_session(m),m) if m.role=='assistant' else None
    extra=('\n\n拓展：\n'+'\n'.join('- '+s for s in note['extra'])) if note and note['extra'] else ''
    tags=[{'kind':'gap','category':note['type'],'text':note['point'],'candidate':True}] if note else []
    return {
        "revision": m.revision,
        "id": m.id,
        "role": m.role,
        # Iris 回复里的暗号（[复习:12] 等）去掉后给前端，另放在 markers 里
        "text": (markers.strip(m.text)+extra) if m.role == "assistant" else m.text,
        "markers": (markers.parse(m.text)+tags) if m.role == "assistant" else [],
        "image_url": _image_url(m.image_path),
        "image_urls": [_image_url(p) for p in m.images],
        "audio_url": _image_url(m.audio_path),
        "recorded": m.record_batch_id is not None,
        "batch_id": m.record_batch_id,
        "misheard": m.misheard,
        "material": _attached_material(m) if m.role == "material" else None,
        "materials": _material_refs(m),
        "correction": m.correction,
        "kind": m.kind,
        "created_at": m.created_at.isoformat(),
    }


def _material_refs(m: Message) -> list:
    """这句 @ 的资料：标题和类型；删掉的资料只留“已删除”。"""
    if not m.material_refs:
        return []
    from .models import Material
    db = object_session(m)
    out = []
    for mid in m.material_refs:
        mat = db.get(Material, mid) if db is not None else None
        out.append({"id": mid, "title": mat.title, "kind": mat.kind} if mat else {"id": mid, "title": "（资料已删除）", "kind": None})
    return out


def _attached_material(m: Message) -> dict:
    mat = m.material
    if mat is None:  # 资料已删除
        return {"id": None, "title": m.text, "status": "deleted", "progress": None, "mode": m.material_mode or "ask"}
    return {"id": mat.id, "title": mat.title, "status": mat.status, "progress": mat.progress,
            "mode": m.material_mode or "ask"}


def _mastery(g: Gap) -> str:
    """掌握程度：在对话里自己用对过 → 新场景用对；复习中独立作答通过过 → 独立说出；否则取最近一次遭遇的程度。"""
    if any(r.mode == "chat" and r.verdict in ("pass", "used") for r in g.reviews):
        return "新场景用对"
    if any(r.mode in ("text", "voice", "drill") and r.verdict == "pass" for r in g.reviews):
        return "独立说出"
    return g.encounters[-1].level if g.encounters else "已解释"


def attempt_out(r: ReviewAttempt) -> dict:
    return {
        "id": r.id,
        "mode": r.mode,
        "answer_text": r.answer_text,
        "audio_url": _image_url(r.audio_path),
        "verdict": r.verdict,
        "ai_verdict": r.ai_verdict,
        "feedback": r.feedback,
        "disputed": r.disputed,
        "dispute_reason": r.dispute_reason,
        "conversation_id": r.conversation_id,
        "created_at": r.created_at.isoformat(),
    }


def _unit_label(db: Session | None, unit_id: int | None) -> str | None:
    unit = db.get(Unit, unit_id) if db is not None and unit_id else None
    return f"{unit.display}（{unit.sense}）" if unit and unit.sense else unit.display if unit else None


def _conversation_exists(db: Session | None, conv_id: int | None) -> bool:
    return bool(db is not None and conv_id and db.get(Conversation, conv_id))


def _material_ref(e: Encounter) -> dict | None:
    if e.material is None:
        return None
    pos = materials.segment_label(e.material.segments, e.material_seg) if e.material_seg is not None else None
    return {"id": e.material.id, "title": e.material.title, "seg": e.material_seg, "pos": pos}


def _image_urls(paths: list[str]) -> list[str]:
    return [url for path in paths if isinstance(path, str) and (url := _image_url(path))]


def _card_refs(refs: list[dict] | None) -> list[dict]:
    return [ref for ref in refs if isinstance(ref, dict)
            and type(ref.get("message_id")) is int and 0 < ref["message_id"] < 2**63
            and type(ref.get("revision")) is int and ref["revision"] >= 0] if isinstance(refs, list) else []


def _cited_paragraphs(answer_refs: list[dict], messages: dict[int, Message], source_convs: set[int]) -> str:
    content = []
    seen = set()
    for ref in answer_refs:
        msg = messages.get(ref["message_id"])
        if (msg is None or msg.role != "assistant" or msg.revision != ref["revision"]
                or msg.conversation_id not in source_convs or not isinstance(ref.get("paragraphs"), list)):
            continue
        paragraphs = [p for p in re.split(r"\n[ \t]*\n", markers.strip(msg.text).strip()) if p.strip()]
        for number in ref["paragraphs"]:
            if type(number) is int and 1 <= number <= len(paragraphs) and (msg.id, number) not in seen:
                seen.add((msg.id, number))
                content.append(paragraphs[number - 1])
    return "\n\n".join(content)


def _legacy_card_context(g: Gap, db: Session | None) -> tuple[int | None, int | None, list[str]]:
    if db is None:
        return None, None, []
    fallback = None
    anchor = None
    for encounter in reversed(g.encounters):
        if not _conversation_exists(db, encounter.conversation_id):
            continue
        records = encounter.source_records if isinstance(encounter.source_records, dict) else {}
        source_ids = sorted((int(key) for key in records if isinstance(key, str) and len(key) <= 19
                             and key.isascii() and key.isdecimal()), reverse=True)
        if fallback is None:
            # A cached encounter image cannot stand in for a deleted or mismatched exact reference.
            fallback = (encounter.conversation_id, None, [] if source_ids else _image_urls([encounter.image_path]))
        for message_id in source_ids:
            msg = db.get(Message, message_id) if 0 < message_id < 2**63 else None
            if (msg is None or msg.deleted_at is not None or msg.role != "user"
                    or msg.conversation_id != encounter.conversation_id):
                continue
            images = _image_urls(msg.images)
            if images:
                return msg.conversation_id, msg.id, images
            if anchor is None:
                anchor = msg
    if anchor is not None:
        return anchor.conversation_id, anchor.id, []
    return fallback or (None, None, [])


def _imported_card_context(card: GapCard, db: Session | None) -> tuple[int | None, int | None, list[str], str]:
    sources = _card_refs(card.sources)
    answer_refs = _card_refs(card.answer_refs)
    message_ids = {ref["message_id"] for ref in sources + answer_refs}
    messages = {}
    if db is not None and message_ids:
        stmt = select(Message).join(Conversation, Conversation.id == Message.conversation_id).where(
            Message.id.in_(message_ids), Message.deleted_at.is_(None))
        messages = {msg.id: msg for msg in db.scalars(stmt)}
    user_sources = []
    for ref in sources:
        msg = messages.get(ref["message_id"])
        if msg is not None and msg.role == "user" and msg.revision == ref["revision"]:
            user_sources.append(msg)
    anchor = next((msg for msg in user_sources if msg.images), user_sources[0] if user_sources else None)
    images = list(dict.fromkeys(url for msg in user_sources for url in _image_urls(msg.images)))
    content = _cited_paragraphs(answer_refs, messages, {msg.conversation_id for msg in user_sources})
    return anchor.conversation_id if anchor else None, anchor.id if anchor else None, images, content


def _gap_card_out(g: Gap, category: str) -> dict:
    card = g.card
    db = object_session(g)
    legacy = card is None or (not card.sources and not card.answer_refs
                             and (card.title_override is not None or card.content_override is not None))
    if legacy:
        conversation_id, message_id, images = _legacy_card_context(g, db)
        title, content = g.unit.display, g.answer
    else:
        conversation_id, message_id, images, content = _imported_card_context(card, db)
        title = card.title
    subtype = ""
    if card is not None:
        if card.title_override is not None:
            title = card.title_override
        if card.content_override is not None:
            content = card.content_override
        if card.category or not legacy:
            category = card.category
        subtype = card.subtype
    if card is not None and card.leaf and not content:
        content = g.answer  # v3 cards are written at night, not cited from the daytime reply
    result = {"title": title, "content": content, "images": images,
              "conversation_id": conversation_id, "message_id": message_id,
              "category": category, "subtype": subtype}
    if card is not None and card.leaf:
        result.update(leaf=card.leaf, direction=card.direction, role=card.role, episode=card.episode or {})
    if legacy and not conversation_id:
        material = next((ref for encounter in reversed(g.encounters) if (ref := _material_ref(encounter))), None)
        if material:
            result["material"] = material
    return result


def gap_out(g: Gap) -> dict:
    u = g.unit
    category = g.category or taxonomy.guess_category(u.unit_type, g.gap_type)
    return {
        "id": g.id,
        "unit": {
            "id": u.id,
            "type": u.unit_type,
            "key": u.key,
            "display": u.display,
            "sense": u.sense,
            "note": u.note,
            "extra": u.extra,
            "ignored": u.ignored,
            "possible_dup_of": u.possible_dup_of,
            "possible_dup_display": _unit_label(object_session(g), u.possible_dup_of),
            "gap_types": [x.gap_type for x in u.gaps],
        },
        "gap_type": g.gap_type,
        "category": category,
        "card": _gap_card_out(g, category),
        "label": g.label or taxonomy.guess_label(g.gap_type),
        "skills": g.skills,
        "recall_question": g.recall_question,
        "answer": g.answer,
        "status": g.status,
        "review_count": g.review_count,
        "streak": g.streak,
        "solve_streak": schedule.SOLVE_STREAK,
        "due_at": g.due_at.isoformat() if g.due_at else None,
        "stability": g.stability,
        "difficulty": g.difficulty,
        "mastery": _mastery(g),
        "created_at": g.created_at.isoformat(),
        "updated_at": g.updated_at.isoformat(),
        "reviews": [attempt_out(r) for r in g.reviews[-10:]],
        "encounters": [
            {
                "id": e.id,
                "conversation_id": e.conversation_id if _conversation_exists(object_session(g), e.conversation_id) else None,
                "material": _material_ref(e),
                "strength": e.strength,
                "evidence_kind": e.evidence_kind,
                "scene": e.scene,
                "source_text": e.source_text,
                "question": e.question,
                "attempts": e.attempts,
                "clarified": e.clarified,
                "level": e.level,
                "image_url": _image_url(e.image_path),
                "audio_url": _image_url(e.audio_path),
                "clip_url": _image_url(e.clip_path),
                "created_at": e.created_at.isoformat(),
            }
            for e in g.encounters
        ],
    }
