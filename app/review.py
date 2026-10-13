"""复习作答：AI 判卷，以及把作答中发现的新错误记为观察。

判卷范例（judge_examples.json）只放经过人工审核的争议案例：
用户点“AI 判错了”的案例先存进数据库，开发者审核确认后再加入范例，避免模型往错误方向“进化”。
"""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from . import config, extract, llm
from .grammar_points import normalize_point
from .models import Encounter, Gap
from .prompts import JUDGE_SYSTEM, TRANSCRIBE_SYSTEM
from .schedule import VERDICTS

EXAMPLES_FILE = config.BASE_DIR / "app" / "judge_examples.json"
MAX_EXAMPLES = 20
OUTPUT_GAP_TYPES = {"不会用", "说错写错"}  # 需要用户开口或动笔输出的卡片


def _examples_block() -> str:
    try:
        examples = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not examples:
        return ""
    lines = [json.dumps(e, ensure_ascii=False) for e in examples[-MAX_EXAMPLES:]]
    return "\n## 判卷范例（经人工审核，遇到类似情况按范例判）\n" + "\n".join(lines) + "\n"


def _card_text(gap: Gap) -> str:
    latest = gap.encounters[-1] if gap.encounters else None
    unit = gap.unit
    parts = [
        f"GAP 类型：{gap.gap_type}",
        f"回忆问题：{gap.recall_question}",
        f"参考答案：{unit.display}{'（' + unit.sense + '）' if unit.sense else ''}；{gap.answer}",
    ]
    if latest:
        parts.append(f"当时的情景：{latest.scene}")
        if latest.source_text:
            parts.append(f"原句：{latest.source_text}")
    return "\n".join(parts)


def transcribe(audio_path: str) -> str:
    return llm.complete(
        [
            {"role": "system", "content": TRANSCRIBE_SYSTEM},
            {"role": "user", "content": [llm.audio_part(config.UPLOAD_DIR / audio_path)]},
        ],
        config.VOICE_MODEL,
    ).strip()


def judge(gap: Gap, answer_text: str, audio_path: str | None = None) -> dict:
    """返回 {"verdict", "comment", "corrected", "natural", "issues"}。"""
    content: list[dict] = [{
        "type": "text",
        "text": f"{_card_text(gap)}\n\n用户作答（{'语音转写' if audio_path else '打字'}）：{answer_text}",
    }]
    if audio_path:
        content.append(llm.audio_part(config.UPLOAD_DIR / audio_path))
    raw = llm.complete(
        [{"role": "system", "content": JUDGE_SYSTEM.replace("{EXAMPLES}", _examples_block())},
         {"role": "user", "content": content}],
        config.VOICE_MODEL if audio_path else None,
    )
    data = llm.parse_json(raw)
    issues = []
    for i in data.get("issues") or []:
        if isinstance(i, dict):
            issues.append({
                "point": normalize_point(str(i.get("point", ""))),
                "text": str(i.get("text") or "").strip(),
                "note": str(i.get("note") or "").strip(),
            })
    return {
        "verdict": data.get("verdict") if data.get("verdict") in VERDICTS else "fail",
        "comment": str(data.get("comment") or "").strip(),
        "corrected": data.get("corrected") or None,
        "natural": data.get("natural") or None,
        "issues": issues,
    }


def record_new_errors(db: Session, gap: Gap, issues: list[dict], answer_text: str, audio_path: str | None) -> list[dict]:
    """复习作答中出现的错误：在对应语法单元下留弱证据观察（这张卡本身考的错误除外）。
    只有输出类卡片（不会用、说错写错）才记：听写漏听、理解偏差不是“说错写错”。"""
    results = []
    if gap.gap_type not in OUTPUT_GAP_TYPES:
        return results
    by_point: dict[str, list[dict]] = {}
    for issue in issues:
        by_point.setdefault(issue["point"], []).append(issue)
    for point, items in by_point.items():
        unit = extract.resolve_unit(db, {"type": "grammar", "key": point}, [])
        if unit is None or unit.ignored or (unit.id == gap.unit_id and gap.gap_type == "说错写错"):
            continue
        target, is_new = extract.find_or_create_gap(db, unit, "说错写错", {
            "skills": [s for s in gap.skills if s in ("说", "写")][:1] or ["写"],
            "recall_question": f"改正：{answer_text}",
            "answer": "；".join(i["note"] for i in items if i["note"]),
        })
        enc = Encounter(
            strength="weak",
            evidence_kind="复习中出错",
            scene=f"复习「{gap.recall_question}」时作答",
            question=f"作答中出错：{point}",
            attempts=[{"text": answer_text, "errors": [{"point": point, "note": i["note"]} for i in items]}],
            audio_path=audio_path,
            created_at=datetime.now(),
        )
        target.encounters.append(enc)
        upgraded = extract.refresh_status(target, "weak")
        db.flush()
        results.append({"gap_id": target.id, "unit": unit.display, "status": target.status,
                        "is_new": is_new, "upgraded": upgraded, "encounter_id": enc.id})
    return results


def undo_new_errors(db: Session, encounter_ids: list[int]):
    """撤销某次作答留下的观察（用户纠正 AI 判定为通过时调用）。"""
    for enc in [db.get(Encounter, i) for i in encounter_ids]:
        if enc is None:
            continue
        gap = enc.gap
        gap.encounters.remove(enc)
        db.delete(enc)
        db.flush()
        if not gap.encounters and gap.status == "observing":
            unit = gap.unit
            db.delete(gap)
            db.flush()
            if not unit.gaps:
                db.delete(unit)
