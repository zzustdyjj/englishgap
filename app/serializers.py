"""学习数据的响应表示；不提交事务、不修改实体。"""
from sqlalchemy.orm import Session, object_session

from . import markers, materials, schedule, taxonomy
from .models import Conversation, Encounter, Gap, Message, ReviewAttempt, Unit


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
        "correction": m.correction,
        "kind": m.kind,
        "created_at": m.created_at.isoformat(),
    }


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


def gap_out(g: Gap) -> dict:
    u = g.unit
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
        "category": g.category or taxonomy.guess_category(u.unit_type, g.gap_type),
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
