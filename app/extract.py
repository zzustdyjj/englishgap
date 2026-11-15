"""“记录”流程：把上次记录之后的对话交给模型，提炼出 语言单元 → GAP → 遭遇 三层记录并入库。

分工：模型负责判断“是什么、证据强还是弱”；程序负责判重、计数和状态升级，保证结果稳定。
"""

import difflib
import logging
import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clips, config, correct, llm, schedule, taxonomy, weave, markers
from .grammar_points import GRAMMAR_PREFIX, normalize_point
from .models import Conversation, Encounter, Gap, Material, Message, RecordBatch, Unit, UnitAlias
from .prompts import EXTRACT_REVIEW_RULES, EXTRACT_SYSTEM, OCR_SYSTEM
from .message_lock import recording

UNIT_TYPES = {"word", "chunk", "expression", "grammar", "pronunciation"}
GAP_TYPES = {"看不懂", "不会用", "说错写错", "听不出", "分不清"}
log = logging.getLogger(__name__)
LEVELS = {"已解释", "提示下复述", "独立说出", "新场景用对"}
SKILLS = {"读", "听", "说", "写"}
PRONUNCIATION_PREFIX = "发音:"
MAX_CANDIDATES = 80  # 交给模型比对的已有单元上限
DUP_SIMILARITY = 0.85  # 新单元与已有单元相似度超过此值，标记“可能重复”
UPGRADE_CONVERSATIONS = 2  # 弱证据在几个不同对话里出现后升级为“学习中”

_STOPWORDS = {
    "the", "a", "an", "to", "of", "in", "on", "at", "for", "and", "or", "but", "is", "are", "was", "were",
    "be", "it", "this", "that", "you", "i", "me", "my", "we", "he", "she", "they", "do", "does", "did",
    "what", "how", "can", "with", "so", "one's", "sb", "sth", "not", "have", "has", "just", "about",
}


class NothingToRecord(Exception):
    pass


# ---------- 规范键与候选单元 ----------

def norm_text(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'")
    text = re.sub(r"[\"“”.,!?;:()\[\]，。？！；：（）]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def unit_key(unit_type: str, raw_key: str) -> str:
    """生成判重用的规范键。"""
    raw_key = (raw_key or "").strip()
    if unit_type == "grammar":
        return GRAMMAR_PREFIX + normalize_point(raw_key)
    if unit_type == "pronunciation":
        return PRONUNCIATION_PREFIX + norm_text(raw_key.removeprefix(PRONUNCIATION_PREFIX))
    base, _, sense = raw_key.partition("#")
    base = norm_text(base)
    sense = re.sub(r"[（(][^）)]*[）)]", "", sense).strip()  # 去掉括号里的补充说明
    # 只有单词区分义项（normal#师范 / normal#正常）；词块、整句不带义项，避免同一表达因描述不同被拆开
    return f"{base}#{sense}" if unit_type == "word" and sense else base


def _sense_parts(key: str) -> set[str]:
    """义项拆成几个说法：“故意报低价/压价” → {故意报低价, 压价}。"""
    return {p for p in re.split(r"[/、，,；;|或]+", key.partition("#")[2]) if p.strip()}


def _same_sense(a: str, b: str) -> bool:
    """同一个词的两个义项写法是否其实是同一个意思：一个包含另一个，或有共同的说法。"""
    sa, sb = key_sense(a), key_sense(b)
    if not sa or not sb:
        return False
    return sa in sb or sb in sa or bool(_sense_parts(a) & _sense_parts(b))


def key_sense(key: str) -> str:
    return key.partition("#")[2]


def _similar_sense(a: str, b: str) -> bool:
    """义项部分相近（有两个以上相同的字连在一起），可能是同一个意思，标“可能重复”交给用户。"""
    sa, sb = key_sense(a), key_sense(b)
    m = difflib.SequenceMatcher(None, sa, sb, autojunk=False).find_longest_match(0, len(sa), 0, len(sb))
    return m.size >= 2


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z][a-z']+", text.lower())
    return {_stem(w) for w in words if w not in _STOPWORDS and len(w) > 2}


def _unit_base(unit: Unit) -> str:
    return unit.key.partition("#")[0]


def candidate_units(db: Session, transcript: str) -> list[Unit]:
    """挑出和本次对话用词有关的已有单元（语法单元键是固定清单，精确匹配即可，不必比对）。"""
    stems = _stems(transcript)
    if not stems:
        return []
    units = db.scalars(select(Unit).where(Unit.unit_type != "grammar").order_by(Unit.updated_at.desc())).all()
    return [u for u in units if _stems(_unit_base(u)) & stems][:MAX_CANDIDATES]


# ---------- 组装给模型的内容 ----------

def ensure_image_text(messages: list[Message]):
    """整理模型只读文字时，图片先用看得懂图的模型抄成文字（存进消息，只抄一次）。"""
    for m in messages:
        if m.images and m.image_text is None:
            texts = []
            for p in m.images:  # 一次发了几张：逐张抄，用分隔线隔开
                try:
                    texts.append(llm.complete([
                        {"role": "system", "content": OCR_SYSTEM},
                        {"role": "user", "content": [llm.image_part(config.UPLOAD_DIR / p)]},
                    ]).strip())
                except (llm.LLMError, OSError):
                    texts.append("")
            m.image_text = "\n---\n".join(texts)[:4000]


def _build_prompt(messages: list[Message], candidates: list[Unit], text_only: bool = False,
                  with_audio: bool = True) -> tuple[list[dict], dict[int, str], dict[int, str]]:
    """返回给模型的 user 内容（文字 + 截图 + 用户录音），以及 截图编号/录音编号 → 文件名 的映射。
    text_only：图片只给抄下的文字；with_audio=False：不附用户录音（只有转写）。"""
    parts: list[dict] = []
    image_map: dict[int, str] = {}
    audio_map: dict[int, str] = {}

    lines = []
    for u in candidates:
        gap_types = "、".join(g.gap_type for g in u.gaps) or "无"
        lines.append(f"#{u.id} {u.key}（{u.display}）已有 GAP：{gap_types}")
    unit_lines = "\n".join(lines) or "（暂无相关单元）"
    parts.append({"type": "text", "text": f"已有单元（与本次对话可能相关）：\n{unit_lines}\n\n本次学习对话："})

    for m in messages:
        speaker = "用户" if m.role == "user" else "AI"
        line = f"{speaker}{'（语音）' if m.audio_path else ''}：{m.text}"
        for p in m.images:  # 一条消息可能带几张截图，各自编号，遭遇的现场可以指向其中任一张
            n = len(image_map) + 1
            image_map[n] = p
            line += f" [图片{n}]"
        if m.images:
            if text_only:
                line += f"（图里的文字：{m.image_text or '没有抄出文字'}）"
        if m.audio_path:
            n = len(audio_map) + 1
            audio_map[n] = m.audio_path
            line += f" [录音{n}]"
        if m.misheard:
            line += " 【用户点了“没听懂”】"
        if m.role == "user" and (fixes := correct.summary(m.correction)):
            line += f" 【系统标出：{fixes}】"
        parts.append({"type": "text", "text": line})
        if m.images and not text_only:
            parts += [llm.image_part(config.UPLOAD_DIR / p) for p in m.images]
        # 只附上用户的录音（发音证据）；AI 的语音由已知文字合成，不必再听
        if m.audio_path and m.role == "user" and with_audio:
            parts.append(llm.audio_part(config.UPLOAD_DIR / m.audio_path))
    return parts, image_map, audio_map


# ---------- 入库：单元 → GAP → 遭遇 ----------

def _s(value) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _skills(values) -> list[str]:
    out: list[str] = []
    for v in values or []:
        if v in SKILLS and v not in out:
            out.append(v)
    return out


def _is_possible_dup(new_key: str, other: Unit) -> bool:
    new_base, _, new_sense = new_key.partition("#")
    old_base, _, old_sense = other.key.partition("#")
    if new_base == old_base and new_sense and old_sense:
        return _similar_sense(new_key, other.key)  # 不同义项本该分开；写法相近的才提示
    return difflib.SequenceMatcher(None, new_base, old_base).ratio() >= DUP_SIMILARITY


def find_unit_by_key(db: Session, key: str) -> Unit | None:
    """按规范键找单元，也认合并、改名前的旧键。"""
    unit = db.scalars(select(Unit).where(Unit.key == key)).first()
    if unit is None:
        alias = db.scalars(select(UnitAlias).where(UnitAlias.key == key)).first()
        unit = alias.unit if alias else None
    return unit


def resolve_unit(db: Session, data: dict, candidates: list[Unit]) -> Unit | None:
    utype = data.get("type") if data.get("type") in UNIT_TYPES else "expression"
    key = unit_key(utype, _s(data.get("key")) or _s(data.get("display")) or "")
    if key in ("", GRAMMAR_PREFIX, PRONUNCIATION_PREFIX):
        return None

    unit = None
    uid = data.get("existing_unit_id")
    if isinstance(uid, int):
        unit = db.get(Unit, uid)
    if unit is None:
        unit = find_unit_by_key(db, key)
    if unit is None and utype == "word" and "#" in key:
        # 同一个词、义项写法不同但其实是同一个意思（如“故意报低价”和“故意报低价/压价”）：归到已有单元
        base = key.partition("#")[0]
        unit = next((u for u in db.scalars(select(Unit).where(Unit.key.like(base + "#%")))
                     if u.key.partition("#")[0] == base and _same_sense(key, u.key)), None)
    if unit is not None:
        unit.updated_at = datetime.now()
        return unit

    if utype == "grammar":  # 语法单元显示语法点名称，不显示某一句原话
        display = key.removeprefix(GRAMMAR_PREFIX)
    else:
        display = _s(data.get("display")) or key.partition("#")[0]
    unit = Unit(unit_type=utype, key=key, display=display, sense=_s(data.get("sense")))
    if utype != "grammar":
        dup = next((c for c in candidates if _is_possible_dup(key, c)), None)
        unit.possible_dup_of = dup.id if dup else None
    db.add(unit)
    db.flush()
    candidates.append(unit)  # 同一批里后面的条目也能匹配到它
    return unit


def find_or_create_gap(db: Session, unit: Unit, gap_type: str, item: dict,
                      category: str = "", label: str = "") -> tuple[Gap, bool]:
    gap = db.scalars(select(Gap).where(Gap.unit_id == unit.id, Gap.gap_type == gap_type)).first()
    skills = _skills(item.get("skills")) or (taxonomy.skills_of(category) if category else [])
    if gap is None:
        gap = Gap(
            unit_id=unit.id,
            gap_type=gap_type,
            category=category or taxonomy.guess_category(unit.unit_type, gap_type),
            label=label or taxonomy.guess_label(gap_type),
            skills=skills,
            recall_question=_s(item.get("recall_question")) or "",
            answer=_s(item.get("answer")) or "",
            status="observing",
        )
        db.add(gap)
        db.flush()
        return gap, True
    gap.skills = gap.skills + [s for s in skills if s not in gap.skills]  # 第一项是主类别，保持不变
    gap.category = gap.category or category or taxonomy.guess_category(unit.unit_type, gap_type)
    gap.label = gap.label or label or taxonomy.guess_label(gap_type)
    gap.recall_question = gap.recall_question or _s(item.get("recall_question")) or ""
    gap.answer = gap.answer or _s(item.get("answer")) or ""
    gap.updated_at = datetime.now()
    return gap, False


def refresh_status(gap: Gap, strength: str, merged: bool = False) -> bool:
    """按证据更新状态，返回是否进入了“学习中”。
    - 已解决的再次遇到：回到学习中（新一轮）
    - 观察中：遇到强证据，或在不同对话中累计出现，升级为学习中
    - 学习中又在别的对话里遇到（又问、又犯）：算一次没想起来，稳定度下降"""
    before = gap.status
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        # Legacy callers (e.g. extra errors in a dedicated review) may add an
        # observation, but only the validated event ledger can score a lapse.
        occasions={e.conversation_id for e in gap.encounters}
        if gap.status=='observing' and (strength=='strong' or len(occasions)>=UPGRADE_CONVERSATIONS):
            gap.status='active';schedule.reset(gap)
            gap.stability=2.0
        return before!='active' and gap.status=='active'
    if gap.status == "solved":
        gap.status = "active"
    elif gap.status == "observing":
        # 每段对话算一个场合；复习中发现的（没有对话）按日期算场合
        occasions = {e.conversation_id or f"review:{(e.created_at or datetime.now()).date()}" for e in gap.encounters}
        if strength == "strong" or len(occasions) >= UPGRADE_CONVERSATIONS:
            gap.status = "active"
    elif gap.status == "active" and not merged:
        schedule.event(gap, "fail")
    upgraded = before != "active" and gap.status == "active"
    if upgraded:
        schedule.reset(gap)
    return upgraded


def _clean_attempts(raw) -> list[dict]:
    attempts = []
    for a in raw or []:
        if not isinstance(a, dict) or not _s(a.get("text")):
            continue
        errors = [
            {"point": normalize_point(e.get("point", "")), "note": _s(e.get("note")) or ""}
            for e in a.get("errors") or []
            if isinstance(e, dict)
        ]
        attempts.append({"text": _s(a["text"]), "errors": errors})
    return attempts


_MERGE_FIELDS = ("strength", "evidence_kind", "scene", "source_text", "question", "attempts", "clarified", "level",
                 "image_path", "audio_path")


def _add_encounter(gap: Gap, conv: Conversation, batch: RecordBatch, before: dict | None = None,
                   **fields) -> tuple[Encounter, bool]:
    """记一次遭遇。同一段对话分几次记录时，同一个 GAP 的新证据并到上次那条遭遇里，不另记一条。
    返回 (遭遇, 是否合并)；合并前的内容存进 before，撤销本次记录时恢复。"""
    earlier = next((e for e in gap.encounters
                    if e.id and e.conversation_id == conv.id and e.record_batch_id != batch.id), None)
    if earlier is None:
        enc = Encounter(conversation_id=conv.id, record_batch_id=batch.id, **fields)
        gap.encounters.append(enc)
        return enc, False
    if before is not None:
        before.setdefault(f"enc:{earlier.id}", {k: getattr(earlier, k) for k in _MERGE_FIELDS})
    if fields.get("strength") == "strong" and earlier.strength != "strong":  # 又追问了：升级为强证据
        earlier.strength = "strong"
        earlier.evidence_kind = fields.get("evidence_kind") or earlier.evidence_kind
    seen = {a["text"] for a in earlier.attempts or []}
    new_attempts = [a for a in fields.get("attempts") or [] if a["text"] not in seen]
    if new_attempts:
        earlier.attempts = (earlier.attempts or []) + new_attempts
    for k in ("clarified", "level"):  # 以后来的理解为准
        if fields.get(k):
            setattr(earlier, k, fields[k])
    for k in ("scene", "source_text", "question", "image_path", "audio_path"):  # 原来没有的才补上
        if not getattr(earlier, k) and fields.get(k):
            setattr(earlier, k, fields[k])
    return earlier, True


def _conversation_unit(data: dict, units: list[Unit]) -> Unit | None:
    """同一段对话里接着聊到同一个词或表达（义项写法可能不同），归到这段对话以前记过的那个单元。"""
    utype = data.get("type") if data.get("type") in UNIT_TYPES else "expression"
    if utype in ("grammar", "pronunciation") or not units:
        return None
    base = unit_key(utype, _s(data.get("key")) or _s(data.get("display")) or "").partition("#")[0]
    display = norm_text(_s(data.get("display")) or "")
    for u in units:
        if u.unit_type in ("grammar", "pronunciation"):
            continue
        if base and u.key.partition("#")[0] == base or display and norm_text(u.display) == display:
            return u
    return None


def apply_items(db: Session, conv: Conversation, batch: RecordBatch, items: list, candidates: list[Unit],
                image_map: dict[int, str], audio_map: dict[int, str],
                conversation_units: list[Unit] | None = None) -> list[dict]:
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        from .gap_learning.recording import apply_items as apply_learning
        return apply_learning(db, conv, batch, items, candidates, image_map, audio_map)
    results: list[dict] = []
    touched: set[tuple[int, str]] = set()  # 本批已处理的 (单元, GAP 类型)，避免重复留观察
    before: dict[str, dict] = {}  # 已有 GAP 在本批之前的复习进度，撤销记录时恢复

    def remember(gap: Gap, is_new: bool):
        if not is_new:
            before.setdefault(str(gap.id), schedule.snapshot(gap))

    def report(gap: Gap, is_new: bool, upgraded: bool, merged: bool = False):
        results.append({
            "gap_id": gap.id, "unit": gap.unit.display, "gap_type": gap.gap_type,
            "category": gap.category, "label": gap.label, "status": gap.status, "is_new": is_new, "upgraded": upgraded, "merged": merged,
        })

    practice_errors: list[tuple[dict, dict, Encounter]] = []  # (尝试, 所属条目, 所属遭遇)

    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        from .tutor.features import feature_enabled
        from .tutor.evidence import allow_extracted_item
        if feature_enabled(db, 'teaching_policy') and not allow_extracted_item(db, conv, item, audio_map):
            continue
        unit_data = dict(item.get("unit") or {})
        if unit_data.get("type") not in UNIT_TYPES and item.get("category") in taxonomy.CATEGORIES:
            unit_data["type"] = taxonomy.CATEGORY_UNIT[item["category"]]
        unit = _conversation_unit(unit_data, conversation_units or []) or resolve_unit(db, unit_data, candidates)
        if unit is None:
            continue
        if item.get("category") in taxonomy.CATEGORIES or item.get("label") in taxonomy.LABELS:
            category, label, gap_type = taxonomy.normalize(item, unit.unit_type)
        else:  # 旧格式：只有 gap_type
            gap_type = item.get("gap_type") if item.get("gap_type") in GAP_TYPES else "看不懂"
            category, label, _ = taxonomy.normalize({**item, "gap_type": gap_type}, unit.unit_type)
        evidence = item.get("evidence") or {}
        strength = "weak" if evidence.get("strength") == "weak" else "strong"
        if unit.ignored and strength == "weak":  # 用户忽略的单元：弱证据不记
            continue
        gap, is_new = find_or_create_gap(db, unit, gap_type, item, category, label)
        remember(gap, is_new)
        touched.add((unit.id, gap_type))

        enc_data = item.get("encounter") or {}
        image_ref, audio_ref = enc_data.get("image_ref"), enc_data.get("audio_ref")
        level = _s(enc_data.get("level"))
        attempts = _clean_attempts(enc_data.get("attempts"))
        if level in LEVELS and level != "已解释" and not attempts:  # 没有用户自己说的原话，不能算掌握得更好
            level = "已解释"
        if not unit.extra and (extra := _s(item.get("extra"))):  # AI 补充的拓展笔记：第一次写上，以后不覆盖
            unit.extra = extra
        enc, merged = _add_encounter(
            gap, conv, batch, before,
            strength=strength,
            evidence_kind=_s(evidence.get("kind")) or "",
            scene=_s(enc_data.get("scene")) or "",
            source_text=_s(enc_data.get("source_text")),
            question=_s(enc_data.get("question")) or "",
            attempts=attempts,
            clarified=_s(enc_data.get("clarified")) or "",
            **({"level": level} if level in LEVELS else {}),
            image_path=image_map.get(image_ref) if isinstance(image_ref, int) else None,
            audio_path=audio_map.get(audio_ref) if isinstance(audio_ref, int) else None,
        )
        upgraded = refresh_status(gap, enc.strength, merged)
        report(gap, is_new, upgraded, merged)
        for attempt in attempts:
            practice_errors.append((attempt, item, enc))

    # 练习中犯的错：在对应语法单元下各留一条“观察”（弱证据），跨对话再次出现才升级
    by_point: dict[str, list[tuple[dict, dict, Encounter]]] = {}
    for attempt, item, enc in practice_errors:
        for err in attempt["errors"]:
            by_point.setdefault(err["point"], []).append((attempt, item, enc))
    for point, uses in by_point.items():
        unit = resolve_unit(db, {"type": "grammar", "key": point}, candidates)
        if unit is None or unit.ignored or (unit.id, "说错写错") in touched:
            continue
        touched.add((unit.id, "说错写错"))
        _, first_item, first_enc = uses[0]
        skill = "说" if "说" in _skills(first_item.get("skills")) else "写"
        gap, is_new = find_or_create_gap(db, unit, "说错写错", {
            "skills": [skill],
            "recall_question": f"改正：{uses[0][0]['text']}",
            "answer": "；".join(e["note"] for a, _, _ in uses for e in a["errors"] if e["point"] == point and e["note"]),
        }, "语法", "说错")
        remember(gap, is_new)
        attempts = []
        for attempt, _, _ in uses:
            if attempt not in attempts:
                attempts.append(attempt)
        _, merged = _add_encounter(
            gap, conv, batch, before,
            strength="weak",
            evidence_kind="练习中出错",
            scene=first_enc.scene,
            question=f"练习“{first_item.get('unit', {}).get('display', '')}”时出错",
            attempts=attempts,
            audio_path=first_enc.audio_path,
        )
        upgraded = refresh_status(gap, "weak", merged)
        report(gap, is_new, upgraded, merged)

    batch.before = before
    batch.results = results
    return results


def _ensure_misheard_items(messages: list[Message], items: list, audio_map: dict[int, str]) -> list:
    """用户点了“没听懂”是最明确的信号：模型没把它整理成“听不出”时，程序补上一条。"""
    items = list(items) if isinstance(items, list) else []
    ref_of = {path: n for n, path in audio_map.items()}
    covered = set()
    for item in items:
        if isinstance(item, dict) and (item.get("gap_type") == "听不出" or item.get("category") == "听力"):
            ref = (item.get("encounter") or {}).get("audio_ref")
            if isinstance(ref, int) and ref in audio_map:
                covered.add(audio_map[ref])
    for m in messages:
        if m.role != "assistant" or not m.misheard or not m.text or (m.audio_path and m.audio_path in covered):
            continue
        items.append({
            "unit": {"type": "expression", "key": m.text, "display": m.text},
            "gap_type": "听不出",
            "category": "听力",
            "label": "不懂",
            "skills": ["听"],
            "evidence": {"strength": "strong", "kind": "点了没听懂"},
            "recall_question": "听录音，写下 AI 说的话",
            "answer": m.text,
            "encounter": {
                "scene": "语音对话中没听懂 AI 的这段话",
                "source_text": m.text,
                "question": "没听懂",
                "attempts": [],
                "audio_ref": ref_of.get(m.audio_path),
            },
        })
    return items


def record_misheard(db: Session, conv: Conversation, msg: Message) -> list[dict]:
    """已经记录过的 AI 语音，事后点了“没听懂”：直接补记一张“听不出”的卡。"""
    audio_map = {1: msg.audio_path} if msg.audio_path else {}
    items = _ensure_misheard_items([msg], [], audio_map)
    batch = RecordBatch(conversation_id=conv.id)
    db.add(batch)
    db.flush()
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        from .gap_learning.recording import record_misheard as observe
        results=observe(db,conv,msg,batch)
        batch.results=results;db.commit()
        return results
    results = apply_items(db, conv, batch, items, [], {}, audio_map)
    db.commit()
    return results


_TOKENS = re.compile(r"[a-z0-9]+(?:'[a-z]+)?|[一-鿿]")


def _grounded(quote: str, corpus: set[str]) -> bool:
    """原句是不是真的出现在对话、截图文字或资料里（大部分词对得上就算）。"""
    words = _TOKENS.findall(quote.lower())
    return not words or sum(w in corpus for w in words) >= 0.7 * len(words)


def _drop_ungrounded(db: Session, batch: RecordBatch, messages: list[Message], mats: list):
    """模型写的原句在哪儿都找不到：清空，不留编出来的原句。截图没抄文字时无从核对，不动。"""
    if any(m.images and not m.image_text for m in messages):
        return
    texts = [m.text or "" for m in messages] + [m.image_text or "" for m in messages]
    for mat in mats:
        texts += [s.get("text", "") for s in mat.segments or []]
        texts += [s.get("text", "") for s in (mat.listen or {}).get("sentences", [])]
    corpus = set(_TOKENS.findall(" ".join(texts).lower()))
    for enc in db.scalars(select(Encounter).where(Encounter.record_batch_id == batch.id)):
        if enc.source_text and not _grounded(enc.source_text, corpus):
            enc.source_text = None


def _locate_in(mats: list, quote: str | None):
    """在对话挂着的几份资料里找原句，最近附上的优先。返回 (资料, 段号) 或 (None, None)。"""
    from . import materials
    for m in reversed(mats):
        seg = materials.locate(m, quote)
        if seg is not None:
            return m, seg
    return None, None


def _unrecorded(conv: Conversation) -> list[Message]:
    """还没记录的消息。只有 AI 开口（讨论模式的开场白）、用户还没说话时不算，标了“没听懂”的除外。"""
    from .voice_intent_rollout import learning_allowed
    pending = [m for m in conv.messages if m.record_batch_id is None and m.role != "material" and learning_allowed(m)]
    return pending if any(m.role == "user" or m.misheard for m in pending) else []


def pending_count(conv: Conversation) -> int:
    return len(_unrecorded(conv))


CHUNK_MESSAGES = 24  # 一次交给整理模型的消息数（约 12 轮）：太长了模型读不过来，会漏记


def _chunk(pending: list[Message], limit: int) -> list[Message]:
    """前 limit 条，往后补到 AI 的回答为止：一问一答不拆开。"""
    if len(pending) <= limit:
        return pending
    end = limit
    while end < len(pending) and pending[end].role != "user":
        end += 1
    return pending[:end]


def _candidates(messages: list[Message]) -> list[dict]:
    """Iris 当场标出的学习点（[GAP:类别:内容]），去重。"""
    seen, out = set(), []
    for m in messages:
        if m.role != "assistant":
            continue
        for g in markers.gaps(m.text):
            key = g["text"].lower()
            if key not in seen:
                seen.add(key)
                out.append(g)
    return out


def _uncovered(cands: list[dict], items: list, skipped: list) -> list[str]:
    """当场标了、整理结果里既没记也没说为什么不记的。"""
    seen = " ".join(str(x).lower() for x in [
        *((i.get("unit") or {}).get("display", "") for i in items if isinstance(i, dict)),
        *((i.get("unit") or {}).get("key", "") for i in items if isinstance(i, dict)),
        *((s.get("text", "") if isinstance(s, dict) else s) for s in skipped or []),
    ])
    # 语法、发音点入库时会换成规范的名字（如“wish + past tense”记成“虚拟语气…”），按文字对不上，不查
    return [c["text"] for c in cands if c["category"] not in ("语法", "发音") and c["text"].lower() not in seen]


@recording
def record(db: Session, conv: Conversation, limit: int | None = None) -> list[dict]:
    """记录还没整理的消息。limit：只做前面这么多条（分段整理，见 organize / record_all）。"""
    pending = _unrecorded(conv)
    if not pending:
        raise NothingToRecord()
    if limit:
        pending = _chunk(pending, limit)

    from . import daily, night_gap_job
    covered_days = {daily.day_key(m.created_at) for m in pending}
    review_only = night_gap_job.enabled() and all(night_gap_job.admitted(db, day) for day in covered_days)

    candidates = candidate_units(db, "\n".join(m.text for m in pending))
    known = {u.id for u in candidates}
    conversation_units = list(db.scalars(select(Unit).join(Gap).join(Encounter)
                                         .where(Encounter.conversation_id == conv.id)).unique())
    for u in conversation_units:
        if u.id not in known:  # 这段对话以前记过的单元也交给模型参考
            candidates.append(u)
            known.add(u.id)
    has_audio = any(m.audio_path and m.role == "user" for m in pending)
    model = config.ORGANIZE_MODEL
    text_only = config.ORGANIZE_TEXT_ONLY
    if model == config.LLM_MODEL and has_audio and not text_only:
        model = config.VOICE_MODEL  # 默认配置：用能听录音的模型，发音问题也听得出来
    if text_only:
        ensure_image_text(pending)
    parts, image_map, audio_map = _build_prompt(pending, candidates, text_only=text_only,
                                                with_audio=model == config.VOICE_MODEL)
    from .voice_intent_rollout import learning_allowed
    earlier = [m for m in conv.messages if m.record_batch_id is not None and m.role != "material" and learning_allowed(m)][-12:]
    if earlier:
        lines = "\n".join(f"{'用户' if m.role == 'user' else 'AI'}：{m.text}" for m in earlier)
        parts.insert(0, {"type": "text", "text": "这段对话前面的部分已经记录过，下面只作上下文，用来判断用户是不是在追问、后来有没有弄懂；"
                         "不要为这部分重复输出记录，只为“本次学习对话”里的新内容输出。\n此前的对话：\n" + lines})
    from . import materials
    mats = materials.conversation_materials(db, conv)
    if mats:
        titles = "、".join(f"《{m.title}》" for m in mats)
        parts.insert(0, {"type": "text", "text": f"这段对话附上了学习资料{titles}。"
                         "用户问到资料里的内容时，encounter.source_text 照抄资料里的原句，scene 写明是在看哪份资料时遇到的。"
                         "用户自己说的、写的句子（包括说错的）不是资料里的，source_text 不要写资料原句。"})
    cands = [] if review_only else _candidates(pending)
    if cands:  # 当场标出的学习点：逐条决定记不记，不能悄悄漏掉
        parts.append({"type": "text", "text": "\n【Iris 当场标出的候选，逐条决定：记就输出一条 items；不记就写进 skipped 并说明原因】\n"
                      + "\n".join(f"- {c['category']}：{c['text']}" for c in cands)})
    drill_ids = weave.drilled_ids(pending)  # 专门复习时 Iris 问到的
    review_gaps = weave.judge_list(db, conv, candidates, drill_ids)  # 学生可能在对话里自己用上了以前的 GAP
    if review_gaps:
        parts.append({"type": "text", "text": weave.prompt_block(review_gaps, drill_ids) + "\n" + EXTRACT_REVIEW_RULES})
    from .gap_learning.rollout import enabled as gap_learning_enabled
    new_learning = gap_learning_enabled()
    extra_rules = ''
    if new_learning:
        from .gap_learning.prompts import RECORD_RULES, source_block
        from .gap_learning.evidence import digest, text_of
        learning_sources={m.id:digest(text_of(db,m)) for m in earlier+pending if not m.deleted_at}
        extra_rules = RECORD_RULES
        parts.append({"type": "text", "text": source_block(db, earlier + pending)})
    if review_only:
        extra_rules += "\n本批的 GAP 已按原对话入库。只判定复习结果和能力观察，items 必须为空数组。"
    messages = [{"role": "system", "content": EXTRACT_SYSTEM + extra_rules}, {"role": "user", "content": parts}]
    def complete_record():
        parsed=llm.parse_json(llm.complete(messages, model=model))
        if review_only and isinstance(parsed, dict):
            parsed["items"] = []
        if new_learning:
            from .gap_learning.prompts import validate_payload
            validate_payload(parsed)
        return parsed
    try:
        data = complete_record()
    except llm.LLMError:  # 输出很长时偶尔会写坏 JSON：再要一次
        data = complete_record()
    items = [] if review_only else data.get("items") or []
    if new_learning:
        allowed_sources={m.id for m in pending if m.role=='user'}
        for mid,fingerprint in learning_sources.items():
            source=db.get(Message,mid)
            if source is None:
                raise llm.LLMError('学习来源已变化，请稍后重新整理')
            db.refresh(source)
            if source.deleted_at or digest(text_of(db,source))!=fingerprint:
                raise llm.LLMError('学习来源已变化，请稍后重新整理')
        items=[item for item in items if isinstance(item,dict)
               and isinstance(item.get('learning'),dict)
               and item['learning'].get('source_id') in allowed_sources]
    if missed := _uncovered(cands, items, data.get("skipped")):
        log.warning("会话 %s 整理时漏了当场标出的候选：%s", conv.id, "、".join(missed))

    if not review_only and not new_learning:
        items = _ensure_misheard_items(pending, items, audio_map)

    batch = RecordBatch(conversation_id=conv.id)
    db.add(batch)
    db.flush()
    results = apply_items(db, conv, batch, items, candidates, image_map, audio_map, conversation_units)
    if new_learning and not review_only:
        from .gap_learning.recording import record_misheard as observe_misheard
        for msg in pending:
            if msg.role=='assistant' and msg.misheard:
                results+=observe_misheard(db,conv,msg,batch)
    if review_gaps:
        results = weave.apply_reviews(db, conv, batch, data.get("reviews") or [], review_gaps, pending, results,
                                      drill_ids)

    clip_ids: list[int] = []
    if mats:  # 记下原句在哪份资料的哪一段，复习时能回到原文；最近附上的资料优先
        for enc in db.scalars(select(Encounter).where(Encounter.record_batch_id == batch.id)):
            material, seg = _locate_in(mats, enc.source_text)
            if seg is None and enc.gap.gap_type != "说错写错":
                # 模型有时把用户的提问当成原句：改用单词/表达本身在资料里找，找到就用资料原句
                for name in materials.unit_names(enc.gap.unit):
                    material, seg = _locate_in(mats, name)
                    if seg is not None:
                        break
                if seg is not None:
                    enc.source_text = material.segments[seg]["text"]
            if seg is not None:  # 只有真能在资料里找到才关联；用户自己说错的句子不算
                enc.material_id, enc.material_seg = material.id, seg
                if material.kind == "audio":
                    clip_ids.append(enc.id)

    db.flush()
    _drop_ungrounded(db, batch, [m for m in conv.messages if learning_allowed(m)], mats)

    for m in pending:
        m.record_batch_id = batch.id
    db.commit()
    clips.start(clip_ids)  # 后台截原声片段，听力卡复习时播放
    return results
