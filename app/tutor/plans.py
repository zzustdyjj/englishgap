"""Persist progress and interruption notices independently of a live connection."""
from sqlalchemy import select
from .models import TutorPlanRecord
from .audio_analysis import lock_source
from ..models import Message


def save_progress(db,execution,ctx,topic=None):
    lock_source(db,ctx.source_message_id,ctx.conversation_id)
    row=db.get(TutorPlanRecord,execution.plan.id)
    if row is None:
        row=TutorPlanRecord(id=execution.plan.id,conversation_id=ctx.conversation_id,device_id=ctx.device_id,
                call_id=ctx.call_id,source_message_id=ctx.source_message_id,plan=execution.plan.draft.model_dump(),
                topic=topic or {})
        db.add(row)
    row.status,row.revision,row.next_step=execution.status,execution.revision,execution.index
    db.flush()


def recover_interruption(db,conversation_id,device_id):
    row=db.scalar(select(TutorPlanRecord).where(TutorPlanRecord.conversation_id==conversation_id,
                  TutorPlanRecord.device_id==device_id).order_by(TutorPlanRecord.created_at.desc()).limit(1))
    if not row or row.status not in {'ready','running','waiting','interrupted'}:return None
    source=db.get(Message,row.source_message_id)
    if not source or source.deleted_at is not None:return None
    topic=row.topic
    if topic.get('message_id'):
        anchor=db.get(Message,topic['message_id'])
        if not anchor or anchor.deleted_at is not None or anchor.conversation_id!=conversation_id:topic={}
    # A left-over running record after process loss is also interrupted, never resumed.
    info={'plan_id':row.id,'status':'interrupted','next_step':row.next_step,
          'topic':topic,'request':source.text,'detail':'上次语音操作已中断，没有自动重播。你可以重新提出要求，或继续刚才的话题。'}
    row.status='reported';db.flush()
    return info
