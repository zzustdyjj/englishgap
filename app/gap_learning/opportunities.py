"""Transactional, account-local budgets; model can decline every opportunity."""
from datetime import datetime,timedelta
import re
import uuid
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from ..models import Gap,Message,Unit
from .. import markers
from ..daily import day_key
from .models import ReviewOpportunity,ReviewControl
from .contracts import ReviewContext
from .rollout import enabled

QUESTION=re.compile(r'[?？]|为什么|什么意思|怎么说|怎么用|没听懂|听不懂|解释|慢一点|再说|重复|等我|难过|伤心|焦虑|help me|explain|repeat|slower|wait for me',re.I)
PRACTICE=re.compile(r'考考我|测测我|练一下|带我练|开始复习|quiz me|test me|let.s practi[cs]e',re.I)
DECLINE=re.compile(r'别复习|不复习|不要复习|不用复习|先不练|别考|换个话题|stop.*(review|quiz|practi)|no.*(review|quiz)',re.I)


def _turn_index(db, source_id):
    messages=list(db.scalars(select(Message).where(
        Message.id<=source_id,Message.deleted_at.is_(None),Message.kind.is_(None)).order_by(Message.id)))
    count=0;pending=None
    for msg in messages:
        if msg.role=='user':
            pending=msg
        elif msg.role=='assistant' and pending:
            if len(re.findall(r'[a-z]+|[一-鿿]',pending.text or '',re.I))>=4:
                count+=1
            pending=None
    return count


def _paused(db,ctx):
    msg=db.get(Message,ctx.source_id)
    if not msg or msg.deleted_at or msg.kind=='incomplete' or msg.role!='user' or msg.conversation_id!=ctx.conversation_id:
        return True
    # Observe explicit controls before checking current content. State is persisted,
    # so reconnecting or switching devices cannot silently erase a refusal.
    recent=db.scalars(select(Message).where(Message.conversation_id==ctx.conversation_id,
        Message.id<=ctx.source_id,Message.role=='user',Message.deleted_at.is_(None),Message.kind.is_(None)).order_by(Message.id.desc()).limit(20))
    for m in recent:
        if DECLINE.search(m.text or ''):
            scope='day:'+day_key(m.created_at) if re.search('今天|today',m.text,re.I) else f'conversation:{ctx.conversation_id}'
            if not db.get(ReviewControl,scope):
                db.add(ReviewControl(key=scope,value={'source_id':m.id}))
            break
    db.flush()
    return bool(db.get(ReviewControl,'day:'+day_key(ctx.now))
                or db.get(ReviewControl,f'conversation:{ctx.conversation_id}'))


def select_candidates(db,ctx: ReviewContext):
    if not enabled():
        return []
    rows=list(db.scalars(select(Gap).join(Unit).where(
        Gap.status.in_(['active','solved']),Unit.ignored.is_(False),
        Gap.category.not_in(['听力','发音']))))
    eligible=[g for g in rows if (g.due_at is None or g.due_at<=ctx.now+timedelta(days=3))
              and not (g.last_reviewed_at and day_key(g.last_reviewed_at)==day_key(ctx.now))
              and not any(day_key(e.created_at)==day_key(ctx.now) for e in g.encounters)]
    msg=db.get(Message,ctx.source_id)
    words=set(re.findall(r'[a-z]{3,}|[一-鿿]{2,}',(msg.text if msg else '').lower()))
    def rank(g):
        scene=' '.join(e.scene or '' for e in g.encounters[-3:])
        hay=f'{g.unit.display} {g.recall_question} {scene}'.lower()
        overlap=sum(w in hay for w in words)
        return (-overlap,g.status=='solved',g.due_at or g.created_at,g.id)
    return sorted(eligible,key=rank)[:4]


def reserve(db,ctx: ReviewContext,gap_id: int,mode: str) -> ReviewOpportunity | None:
    if not enabled() or mode not in {'incidental','redirect'}:
        return None
    # Acquire a SQLite write lock before reading budgets (also serializes devices).
    db.execute(insert(ReviewControl).values(key='_budget_lock',value={})
               .on_conflict_do_update(index_elements=['key'],set_={'value':{}}))
    paused=_paused(db,ctx)
    msg=db.get(Message,ctx.source_id)
    if paused or ctx.blocked or not msg or QUESTION.search(msg.text or '') or PRACTICE.search(msg.text or ''):
        return None
    gap=db.get(Gap,gap_id)
    if not gap or gap.unit.ignored or gap.status not in {'active','solved'}:
        return None
    if db.scalar(select(ReviewOpportunity.id).where(ReviewOpportunity.source_id==ctx.source_id)):
        return None
    recent=list(db.scalars(select(ReviewOpportunity).where(
        ReviewOpportunity.state.in_(['reserved','emitted'])).order_by(ReviewOpportunity.created_at.desc())))
    # Abandoned pre-generation reservations expire without counting as questions.
    for row in recent:
        if row.state=='reserved' and ctx.now-row.created_at>timedelta(minutes=2):
            row.state='cancelled'
    recent=[o for o in recent if o.state!='cancelled']
    index=_turn_index(db,ctx.source_id)
    if recent and index-max(o.turn_index for o in recent)<8:
        return None
    if any(o.gap_id==gap_id and day_key(o.created_at)==day_key(ctx.now) for o in recent):
        return None
    redirects=[o for o in recent if o.mode=='redirect' and o.created_at>ctx.now-timedelta(minutes=30)]
    if mode=='redirect' and (len(redirects)>=2 or any(
            o.created_at>ctx.now-timedelta(minutes=10) for o in redirects)):
        return None
    row=ReviewOpportunity(id=uuid.uuid4().hex,gap_id=gap_id,source_id=ctx.source_id,
        conversation_id=ctx.conversation_id,mode=mode,question=gap.recall_question,
        created_at=ctx.now,turn_index=index)
    db.add(row);db.flush()
    return row


def finalize(db,opportunity_id: str,output_message_id: int | None) -> None:
    row=db.get(ReviewOpportunity,opportunity_id)
    if not row or row.state!='reserved':
        return
    msg=db.get(Message,output_message_id) if output_message_id else None
    if (msg and msg.role=='assistant' and not msg.deleted_at
            and msg.conversation_id==row.conversation_id
            and row.gap_id in markers.review_ids(msg.text)):
        row.state='emitted';row.output_id=msg.id
    else:
        row.state='cancelled'


def complete_turn(db,user_id,reply_id):
    if enabled():
        row=db.scalars(select(ReviewOpportunity).where(ReviewOpportunity.source_id==user_id)).first()
        if row:finalize(db,row.id,reply_id)


def prompt_block(db,conv,ctx=None,blocked=False):
    """No remote call; retain existing private review markers in both transports."""
    base='\n本轮GAP规则：纯拓展不自动加入复习；用户明确想记住/练习才纳入。先完成当前问题，追问不算遗忘。'
    user=db.get(Message,ctx.source_message_id) if ctx and ctx.source_message_id else None
    if not user or user.deleted_at or user.kind=='incomplete':
        return base+'\n本轮不主动制造复习问题。'
    if db.scalar(select(Message.id).where(Message.conversation_id==conv.id,
            Message.id>user.id,Message.role=='assistant',Message.deleted_at.is_(None)).limit(1)):
        return base+'\n等待用户新的输入，不主动发起复习。'
    rc=ReviewContext(conversation_id=conv.id,source_id=user.id,call_id=ctx.call_id or '',
                     now=datetime.now(),blocked=blocked)
    # Rebuilds of the same live context reuse permission, never reserve twice.
    old=db.scalars(select(ReviewOpportunity).where(ReviewOpportunity.source_id==user.id)).first()
    if old and old.state=='reserved' and not blocked and not QUESTION.search(user.text or ''):
        opportunity=old
    else:
        candidates=select_candidates(db,rc)
        opportunity=reserve(db,rc,candidates[0].id,'redirect') if candidates else None
        if not candidates:_paused(db,rc)
    db.commit()  # persist budget before the network/model can yield or disconnect
    if not opportunity:
        return base+'\n本轮没有主动复习额度；自然接话，不为旧GAP提问。用户自己要求练习仍正常执行。'
    gap=db.get(Gap,opportunity.gap_id)
    return base+f'''
本轮最多一个可选的自然复习机会，编号 {gap.id}，情境目标：{gap.recall_question}。
这不是任务：若当前问题未解决、用户需要解释/安慰/播放或正在等待作答，绝不使用。
只有与当下话题真实相邻时才顺势问一句；不生硬转话题，不编造用户经历，不提前给答案。
若使用，回复中附内部标记 [复习:{gap.id}]；否则不附标记。不要朗读标记或说“现在复习”。
用户没接话就跟随他的新话题，不追问。别再引入其他复习目标或独立播放听力题。
'''
