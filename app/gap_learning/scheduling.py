"""Replay validated events from a per-GAP baseline; never undo later good evidence."""
from datetime import timedelta
from sqlalchemy import select
from .. import schedule
from ..daily import day_key
from ..models import Gap
from .contracts import LearningResult
from .models import GapLearningState, GapEvidence
from .evidence import digest, valid_row
from .rollout import enabled


def baseline(db, gap):
    state=db.get(GapLearningState,gap.id)
    if state is None:
        db.flush()
        state=GapLearningState(gap_id=gap.id,baseline={
            **schedule.snapshot(gap), 'review_count':gap.review_count})
        db.add(state); db.flush()
    return state


def apply_result(db, gap, result: LearningResult) -> bool:
    if not enabled():
        return False
    ev=result.evidence
    key=digest(f'{gap.id}:{ev.source_id}:{result.episode}')
    if db.get(GapEvidence,key):
        return False
    baseline(db,gap)
    row=GapEvidence(id=key,gap_id=gap.id,source_id=ev.source_id,batch_id=result.batch_id,
                    episode=result.episode,payload=result.model_dump(mode='json'),
                    source_hashes=ev.source_hashes,occurred_at=ev.occurred_at)
    db.add(row); db.flush()
    rebuild(db,gap.id)
    return True


def rebuild(db,gap_id: int) -> None:
    gap=db.get(Gap,gap_id); state=db.get(GapLearningState,gap_id)
    if gap is None or state is None or not enabled():
        return
    schedule.restore(gap,state.baseline)
    gap.review_count=state.baseline.get('review_count',0)
    rows=[r for r in db.scalars(select(GapEvidence).where(GapEvidence.gap_id==gap_id)
                               .order_by(GapEvidence.occurred_at,GapEvidence.source_id))
          if valid_row(db,r)]
    weak_days=set(); successes={}; scored_days=set()
    # Select one aggregate per practice episode. A hint anywhere in that episode
    # prevents a later immediate copy from being upgraded to independent mastery.
    episodes={}
    for row in rows:
        episodes.setdefault(row.episode,[]).append(row)
    for group in episodes.values():
        scored=[r for r in group if r.payload['evidence']['outcome'] in {'independent','transfer','hinted','fail'}]
        row=(scored or group)[-1]; payload=row.payload; ev=payload['evidence']; now=row.occurred_at
        outcome=ev['outcome']; day=day_key(now)
        if gap.category=='听力' and not ev.get('heard_without_text') and outcome in {'independent','transfer','hinted','fail'}:
            outcome='unassessed'
        hinted=any(r.payload['evidence']['outcome']=='hinted' for r in group)
        if hinted and outcome in {'independent','transfer','shadowed'}:
            outcome='hinted'
        strong=any(r.payload.get('strong',False) for r in group)
        if gap.status=='observing':
            weak_days.add(day)
            if strong or len(weak_days)>=2:
                gap.status='active';schedule.reset(gap,now)
                gap.stability=4.0 if outcome in {'independent','transfer'} else 2.0
                gap.due_at=now+timedelta(days=gap.stability)
            else:
                continue
        if outcome not in {'independent','transfer','hinted','fail'} or day in scored_days:
            continue
        # Failed listening/audio delivery is not measured by model assertion alone.
        if gap.category=='听力' and not ev.get('heard_without_text'):
            continue
        scored_days.add(day)
        was_solved=gap.status=='solved'
        event={'independent':'spontaneous','transfer':'spontaneous','hinted':'hinted','fail':'fail'}[outcome]
        schedule.event(gap,event,now)
        gap.review_count+=1
        if outcome=='fail':
            successes.clear();gap.status='active'
        else:
            if outcome in {'independent','transfer'}:
                successes[day]=ev.get('context_signature','')
            scenes={s for s in successes.values() if s}
            qualified=len(successes)>=3 and len(scenes)>=2
            gap.status='solved' if was_solved or qualified else 'active'
            if gap.status=='solved':
                gap.due_at=now+timedelta(days=min(90,gap.stability))


def invalidate_batch(db,batch_id):
    ids=set()
    for row in db.scalars(select(GapEvidence).where(GapEvidence.batch_id==batch_id)):
        row.invalid_reason='batch_undone';ids.add(row.gap_id)
    db.flush()
    for gid in ids:
        rebuild(db,gid)
    return ids


def apply_attempt(db,gap,attempt):
    """Dedicated review/manual verdict has its own durable attempt, not a fake chat."""
    from .contracts import ValidatedEvidence
    db.add(attempt);db.flush()
    existing=db.get(GapEvidence,digest(f'{gap.id}:{-attempt.id}:attempt:{attempt.id}'))
    if existing:
        db.delete(existing);db.flush()
    outcome={'pass':'independent','partial':'hinted','fail':'fail'}.get(attempt.verdict,'unassessed')
    ev=ValidatedEvidence(source_id=-attempt.id,quote=attempt.answer_text or '用户自评',
        target=gap.unit.key,intent='difficulty',outcome=outcome,source_hashes={},
        occurred_at=attempt.created_at,context_signature='',
        heard_without_text=gap.category=='听力' and attempt.mode=='self')
    return apply_result(db,gap,LearningResult(evidence=ev,gap_id=gap.id,
        episode=f'attempt:{attempt.id}',review_id=attempt.id))
