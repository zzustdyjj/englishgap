import uuid
from types import SimpleNamespace
from test_flow import new_conv
from app.db import SessionLocal
from app.models import Message
from app.tutor.execution import ExecutionState
from app.tutor.planner import validate_plan
from app.tutor.contracts import RequestContext
from datetime import datetime,timezone


def test_interrupted_plan_keeps_topic_and_reconnect_never_replays():
    from app.tutor.plans import save_progress,recover_interruption
    cid=new_conv();device=uuid.uuid4().hex
    with SessionLocal() as db:
        src=Message(conversation_id=cid,role='user',text='先示范，再等我跟读');db.add(src);db.flush()
        ctx=RequestContext('recover',src.text,src.id,cid,'old-call',device,None,datetime.now(timezone.utc))
        plan=validate_plan(db,{'steps':[{'kind':'redemonstrate','text':'Hello there.'},{'kind':'wait','practice':'shadowing'}]},ctx)
        state=ExecutionState(plan);state.next_command()
        save_progress(db,state,ctx,topic={'message_id':src.id,'text':'Talking about the library.'})
        state.status='interrupted';state.revision+=1
        save_progress(db,state,ctx);db.commit()
        assert recover_interruption(db,cid,'other-device') is None
        restored=recover_interruption(db,cid,device)
        assert restored['status']=='interrupted' and restored['topic']['text']=='Talking about the library.'
        assert restored['next_step']==0 and 'commands' not in restored
        db.commit()
        assert recover_interruption(db,cid,device) is None
