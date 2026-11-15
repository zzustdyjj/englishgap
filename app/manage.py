"""GAP 管理：合并重复的单元或 GAP、给单元改名；删除对话。

合并时复习进度取较慢的一边：宁可多复习一次，也不让没掌握的卡提前毕业。
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, extract, schedule
from .models import Conversation, Encounter, Gap, Message, RecordBatch, ReviewAttempt, Unit, UnitAlias


class UnitClash(Exception):
    """改名后的键和另一个已有单元相同。"""

    def __init__(self, unit: Unit):
        self.unit = unit


def delete_gap(db: Session, gap: Gap):
    """删除 GAP；单元下已没有 GAP 时一并删除单元。"""
    unit = gap.unit
    from .gap_learning.models import GapEvidence, GapLearningState, ReviewOpportunity
    for cls in (GapEvidence, GapLearningState, ReviewOpportunity):
        db.query(cls).filter(cls.gap_id==gap.id).delete(synchronize_session=False)
    db.delete(gap)
    db.flush()
    db.expire(unit, ["gaps"])
    if not unit.gaps:
        db.query(Unit).filter(Unit.possible_dup_of == unit.id).update({Unit.possible_dup_of: None})
        db.delete(unit)
        db.flush()


def undo_batch(db: Session, batch: RecordBatch):
    """撤销一次记录：删掉本次的遭遇；本次新建、且没有别的遭遇的 GAP 删掉；
    已有 GAP 的复习进度恢复到记录前（之后复习过的保持现状，以免抹掉复习进度）。
    这段消息变回“未记录”，可以继续聊完再记。"""
    from .gap_learning.rollout import enabled as gap_learning_enabled
    learning_ids=set()
    if gap_learning_enabled():
        from .gap_learning.scheduling import invalidate_batch
        learning_ids=invalidate_batch(db,batch.id)
    encounters = db.query(Encounter).filter(Encounter.record_batch_id == batch.id).all()
    before = batch.before or {}
    # 这次记录里判出的“对话中复习”一起撤掉，复习进度下面按快照恢复
    for attempt in db.query(ReviewAttempt).filter(ReviewAttempt.record_batch_id == batch.id).all():
        if attempt.gap_id not in learning_ids and attempt.verdict != "used" and (g := db.get(Gap, attempt.gap_id)) is not None:
            g.review_count = max(0, g.review_count - 1)
        db.delete(attempt)
    db.flush()
    gaps = {e.gap_id: e.gap for e in encounters}
    for key in before:  # 只合并进旧遭遇、没有新遭遇的 GAP 也要恢复进度
        if key.isdigit() and int(key) not in gaps and (g := db.get(Gap, int(key))) is not None:
            gaps[g.id] = g
    for enc in encounters:
        enc.gap.encounters.remove(enc)
    db.flush()
    for key, snap in before.items():  # 并到旧遭遇里的内容恢复原样
        if key.startswith("enc:") and (enc := db.get(Encounter, int(key[4:]))) is not None:
            for k, v in snap.items():
                setattr(enc, k, v)
    for gap in gaps.values():
        snap = before.get(str(gap.id))
        if snap is None:  # 本次新建的
            if not gap.encounters:
                from .gap_learning.models import GapEvidence
                from .gap_learning.evidence import valid_row
                if not any(valid_row(db,r) for r in db.scalars(select(GapEvidence).where(GapEvidence.gap_id==gap.id))):
                    delete_gap(db, gap)
        else:
            db.expire(gap, ["reviews"])
            if gap.id not in learning_ids and not any(r.created_at >= batch.created_at for r in gap.reviews):
                schedule.restore(gap, snap)
    db.query(Message).filter(Message.record_batch_id == batch.id).update({Message.record_batch_id: None})
    db.delete(batch)
    db.flush()


def _merge_schedule(target: Gap, source: Gap):
    statuses = {target.status, source.status}
    if "active" in statuses:
        slow = min((g for g in (target, source) if g.status == "active"),
                   key=lambda g: (g.stability or 0, g.streak, g.step))
        target.status, target.step, target.streak, target.due_at = "active", slow.step, slow.streak, slow.due_at
        target.stability, target.difficulty, target.lapses = slow.stability, slow.difficulty, slow.lapses
        target.last_recall_at = slow.last_recall_at
        target.used_days = sorted(set(target.used_days or []) | set(source.used_days or []))
    elif statuses == {"solved", "observing"}:
        # 已解决的问题又被观察到：和“再次遇到”一样，回到学习中重新开始
        target.status = "active"
        schedule.reset(target)
    # 都已解决：保持；都在观察中：并完遭遇后再看够不够升级


def merge_gaps(db: Session, source: Gap, target: Gap) -> Gap:
    """把 source 并入 target（同一单元、同一类型），遭遇和复习记录都移过去。"""
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        from .gap_learning.scheduling import merge_evidence
        merge_evidence(db,source,target)
    _merge_schedule(target, source)
    target.skills = target.skills + [s for s in source.skills if s not in target.skills]
    target.recall_question = target.recall_question or source.recall_question
    target.answer = target.answer or source.answer
    target.review_count += source.review_count
    target.last_reviewed_at = max(filter(None, [target.last_reviewed_at, source.last_reviewed_at]), default=None)
    target.created_at = min(target.created_at, source.created_at)
    target.updated_at = datetime.now()

    if source.card is not None:
        from .models import GapCard
        if target.card is None:
            target.card = GapCard(title=source.card.title, category=source.card.category, subtype=source.card.subtype,
                                      title_override=source.card.title_override, content_override=source.card.content_override,
                                      sources=source.card.sources, answer_refs=source.card.answer_refs)
        else:
            sources = {ref['message_id']: ref for ref in source.card.sources or []}
            sources.update({ref['message_id']: ref for ref in target.card.sources or []})
            target.card.sources = list(sources.values())
            if not target.card.answer_refs:
                target.card.answer_refs = source.card.answer_refs

    db.query(Encounter).filter(Encounter.gap_id == source.id).update({Encounter.gap_id: target.id})
    db.query(ReviewAttempt).filter(ReviewAttempt.gap_id == source.id).update({ReviewAttempt.gap_id: target.id})
    db.expire(source, ["encounters", "reviews"])
    db.expire(target, ["encounters", "reviews"])
    db.delete(source)
    db.flush()

    if target.status == "observing":
        extract.refresh_status(target, "weak")
    if gap_learning_enabled():
        from .gap_learning.scheduling import rebuild
        rebuild(db,target.id)
    return target


def change_gap_type(db: Session, gap: Gap, gap_type: str) -> tuple[Gap, bool]:
    """改 GAP 类型；同一单元已有该类型的 GAP 时两者合并。返回 (结果 GAP, 是否合并)。"""
    existing = next((g for g in gap.unit.gaps if g.gap_type == gap_type and g.id != gap.id), None)
    if existing is None:
        gap.gap_type = gap_type
        return gap, False
    return merge_gaps(db, gap, existing), True


def _add_alias(db: Session, unit: Unit, key: str):
    if key == unit.key:
        return
    alias = db.query(UnitAlias).filter(UnitAlias.key == key).first()
    if alias is None:
        unit.aliases.append(UnitAlias(key=key))
    else:
        alias.unit_id = unit.id


def merge_units(db: Session, source: Unit, target: Unit):
    """把 source 单元并入 target：同类型的 GAP 合成一张，其余 GAP 直接移过去。"""
    for gap in list(source.gaps):
        existing = next((g for g in target.gaps if g.gap_type == gap.gap_type), None)
        if existing is not None:
            merge_gaps(db, gap, existing)
        else:
            gap.unit_id = target.id
    db.flush()

    # 旧键都记成 target 的别名，以后模型给出旧键时自动归到 target
    old_keys = [source.key] + [a.key for a in source.aliases]
    for alias in list(source.aliases):
        db.delete(alias)
    db.flush()
    for key in old_keys:
        _add_alias(db, target, key)

    if source.note and source.note not in target.note:
        target.note = "\n".join(filter(None, [target.note, source.note]))
    target.extra = target.extra or source.extra
    db.query(Unit).filter(Unit.possible_dup_of == source.id).update({Unit.possible_dup_of: target.id})
    db.flush()
    db.expire(target, ["gaps", "possible_dup_of"])
    if target.possible_dup_of == target.id:
        target.possible_dup_of = None
    target.updated_at = datetime.now()
    db.expire(source, ["gaps", "aliases"])
    db.delete(source)
    db.flush()


def rename_unit(db: Session, unit: Unit, display: str | None, sense: str | None):
    """修改显示名、义项。单词和词块的判重键随之更新，旧键留作别名。"""
    if display is not None and display.strip():
        unit.display = display.strip()
    if sense is not None:
        unit.sense = sense.strip() or None
    if unit.unit_type in ("grammar", "pronunciation"):  # 这两类的键来自固定清单或音标，不随显示名变
        return
    raw = unit.display + (f"#{unit.sense}" if unit.sense else "")
    new_key = extract.unit_key(unit.unit_type, raw)
    if not new_key or new_key == unit.key:
        return
    clash = extract.find_unit_by_key(db, new_key)
    if clash is not None and clash.id != unit.id:
        raise UnitClash(clash)
    old_key = unit.key
    for alias in [a for a in unit.aliases if a.key == new_key]:
        unit.aliases.remove(alias)
    db.flush()
    unit.key = new_key
    _add_alias(db, unit, old_key)
    db.flush()


def delete_conversations(db: Session, ids: list[int]) -> int:
    """删除对话和它们的截图、录音文件。已记录的 GAP 和文字上下文保留，指向这些文件的地方清空。
    返回删掉了几段。"""
    convs = [c for i in dict.fromkeys(ids) if (c := db.get(Conversation, i)) is not None]
    # 正常关系隐藏垃圾箱消息；整段会话的旧清理入口仍须处理所有子行。
    messages = list(db.scalars(select(Message).where(Message.conversation_id.in_([c.id for c in convs]))))
    paths = {p for m in messages for p in (*m.images, m.audio_path) if p}
    from .gap_learning.evidence import purge_sources
    purge_sources(db,[m.id for m in messages if not m.deleted_at],archive=True)
    from .tutor.audio import purge_message_audio
    paths.update(purge_message_audio(db,{m.id for m in messages}))
    for m in messages:
        if m.deleted_at is not None:
            db.delete(m)
    for c in convs:
        db.delete(c)
    if paths:
        for e in db.scalars(select(Encounter).where(Encounter.image_path.in_(paths) | Encounter.audio_path.in_(paths))):
            if e.image_path in paths:
                e.image_path = None
            if e.audio_path in paths:
                e.audio_path = None
    db.commit()
    for p in paths:
        (config.UPLOAD_DIR / p).unlink(missing_ok=True)
    return len(convs)


def remove_empty_conversations(db: Session, older_than: timedelta = timedelta(hours=1)) -> int:
    """删掉一句话都没说过的对话（只附了资料、或开了没说话）：新对话发了消息才算数。
    刚开的留一会儿，免得删掉正在用的。"""
    spoken = select(Message.conversation_id).where(Message.role.in_(("user", "assistant")))
    ids = list(db.scalars(select(Conversation.id).where(~Conversation.id.in_(spoken),
                                                        Conversation.created_at < datetime.now() - older_than)))
    return delete_conversations(db, ids) if ids else 0
