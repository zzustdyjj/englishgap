"""Realtime adapter for validated actions; never owns the microphone or provider socket."""
import asyncio
from datetime import datetime, timezone
import json
import time
import logging
from ..db import SessionLocal
from ..models import Message
from .. import tts
from .contracts import RequestContext
from .planner import validate_plan
from .execution import ExecutionState
from .preferences import PreferencePatch, apply_preference
from .audio import checked_sentence, save_sentence, bind_reply


class LiveTutor:
    def __init__(self, bridge):
        self.bridge = bridge
        self.execution = None
        self.turn = None
        self.ctx = None
        self.message_id = None
        self.last_context = ''
        self.sent_at = None
        self.action_lock = asyncio.Lock()

    def persist(self,topic=None):
        if not self.execution or not self.ctx:return
        from .plans import save_progress
        with SessionLocal() as db:
            try:save_progress(db,self.execution,self.ctx,topic);db.commit()
            except ValueError:db.rollback()  # Deleted sources cannot resurrect a plan.

    def disconnect(self):
        if self.execution and self.execution.status in {'ready','running','waiting'}:
            self.execution.status='interrupted';self.execution.revision+=1
            if self.turn:self.turn.cancelled=True
            self.persist()
        self.sent_at=None

    def context(self, turn):
        return RequestContext(turn.id, turn.transcript, turn.user['id'] if turn.user else None,
                              self.bridge.conv_id,self.bridge.call_id,self.bridge.device_id,None,datetime.now(timezone.utc))

    def interrupt(self):
        if self.execution:
            self.last_context = json.dumps({'previous_target':self.execution.plan.sentence_ids,
                        'request':self.ctx.user_text if self.ctx else '',
                        'target_text':self.execution.plan.target_text,'pending':self.execution.next_command()},ensure_ascii=False)
            self.execution.cancel()
            if self.turn:self.turn.cancelled=True
            self.persist()
        self.sent_at = None

    async def finish(self, turn):
        await asyncio.wait_for(turn.user_ready.wait(),15)
        if turn.cancelled or not turn.user:
            turn.done=True
            return
        call=turn.tool_calls[0] if len(turn.tool_calls)==1 else None
        ctx=self.context(turn)
        try:
            if call is None or call.get('name') not in {'tutor_action','analyze_audio'}:
                raise ValueError('这次操作不明确，请重新说明要怎样播放或讲解')
            raw=json.loads(call.get('arguments',''))
            analysis_text=None
            if call['name']=='analyze_audio':
                from .analysis_tool import execute
                analysis_text=await asyncio.to_thread(execute,raw,ctx)
                raw={'constraints':{'no_preface':True},'steps':[{'kind':'explain','text':analysis_text[:3000]}]}
            def validate():
                with SessionLocal() as db:
                    from .features import feature_enabled
                    if call['name']=='tutor_action':
                        from .controls import validate_control
                        value=validate_control(db,raw,ctx)
                    else:
                        value=validate_plan(db,raw,ctx)
                    from . import coaching
                    if any(s.kind=='update_preference' for s in value.draft.steps) and not (feature_enabled(db,'preferences') or coaching.enabled()):
                        raise ValueError('Preferences are disabled')
                    db.commit();return value
            plan=await asyncio.to_thread(validate)
            if not analysis_text and plan.sentence_ids:
                from .grounding import ground_content
                plan=await asyncio.wait_for(asyncio.to_thread(ground_content,plan,ctx),35)
            if turn.cancelled or self.bridge.current is not turn:return
            detail=analysis_text or '语音操作：'+' → '.join({'replay':'原声重播','redemonstrate':'重新示范','rephrase':'换一种表达',
                        'explain':'讲解','pause':'停顿','wait':'等你回答','update_preference':'调整要求'}[s.kind] for s in plan.draft.steps)
            if not analysis_text:
                teaching_text='\n\n'.join(s.text for s in plan.draft.steps if s.text)
                if teaching_text:detail+='\n\n'+teaching_text
            self.execution=ExecutionState(plan);self.turn=turn;self.ctx=ctx
        except (ValueError,TypeError,KeyError,TimeoutError,RuntimeError):
            plan=None;detail='这次语音操作没有执行：请明确要重播哪一句、怎样播放；没有可靠词边界时可以整句重播或重新示范。'
        if turn.cancelled or self.bridge.current is not turn:return
        with SessionLocal() as db:
            from .audio_analysis import lock_source
            try:lock_source(db,ctx.source_message_id,ctx.conversation_id)
            except ValueError:
                turn.done=True
                await self.bridge.send('cancelled',turn)
                return
            msg=Message(conversation_id=self.bridge.conv_id,role='assistant',text=detail)
            db.add(msg);db.commit();self.message_id=msg.id
            user=db.get(Message,turn.user['id'])
            user_out,assistant=self.bridge.api.message_out(user),self.bridge.api.message_out(msg)
        turn.raw_reply=detail;turn.done=True
        if plan:
            with SessionLocal() as db:
                anchor=None
                if plan.sentence_ids:
                    row=checked_sentence(db,plan.sentence_ids[0],ctx.conversation_id)
                    anchor=db.get(Message,row.source_message_id)
                if not anchor:
                    from sqlalchemy import select
                    anchor=db.scalar(select(Message).where(Message.conversation_id==ctx.conversation_id,
                            Message.role=='user',Message.id<ctx.source_message_id,Message.deleted_at.is_(None)).order_by(Message.id.desc()).limit(1))
                topic={'message_id':anchor.id,'text':anchor.text} if anchor else {}
            self.persist(topic)
        for tool in turn.tool_calls:
            if tool.get('call_id'):
                await self.bridge.cloud.send(json.dumps({'type':'conversation.item.create','item':{
                    'type':'function_call_output','call_id':tool['call_id'],
                    'output':json.dumps({'accepted':bool(plan),'detail':detail},ensure_ascii=False)}}))
        await self.bridge.send('done',turn,user=user_out,assistant=assistant)
        if plan:await self.advance()

    async def advance(self):
        execution=self.execution
        try:
            await self._advance()
        except Exception as error:
            logging.getLogger(__name__).warning('Tutor action failed type=%s',type(error).__name__)
            if execution is self.execution and execution.status!='cancelled':
                execution.status='failed';self.sent_at=None
                await self.bridge.send('tutor_state',self.turn,status='failed',plan_id=execution.plan.id,
                                       detail='这次播放或分析未完成，可以重试，通话仍然保持')
        finally:
            self.persist()

    async def _advance(self):
        execution=self.execution
        while execution is self.execution:
            cmd=execution.next_command()
            if cmd is None:
                self.sent_at=None
                await self.bridge.send('tutor_state',self.turn,status=execution.status,plan_id=execution.plan.id)
                return
            if self.turn.cancelled:return
            if cmd['kind'] in {'replay','redemonstrate','rephrase','explain'} and not cmd.get('rate_explicit'):
                from .preferences import resolve_preferences
                from .features import feature_enabled
                with SessionLocal() as db:
                    from . import coaching
                    if coaching.enabled():
                        cmd['rate']=coaching.effective(db,self.ctx).values.get('speech_rate',1.0)
                    elif feature_enabled(db,'preferences'):
                        cmd['rate']=resolve_preferences(db,self.ctx).values.get('speech_rate',1.0)
            if cmd['kind']=='update_preference':
                with SessionLocal() as db:
                    if cmd.get('restore_previous'):
                        from .preferences import restore_previous
                        restore_previous(db,f'{execution.plan.id}:{cmd["step_id"]}',cmd['scope'],list(cmd['values']),self.ctx)
                    else:
                        apply_preference(db,PreferencePatch(f'{execution.plan.id}:{cmd["step_id"]}',
                                self.ctx.source_message_id,cmd['scope'],cmd['values']),self.ctx)
                    db.commit()
                execution.ack(cmd['step_id'],cmd['revision'],'ended')
                continue
            if cmd['kind']=='replay':
                with SessionLocal() as db:
                    row=checked_sentence(db,cmd['sentence_id'],self.bridge.conv_id)
                    cmd.update(url=f'/api/tutor/audio/{row.id}',duration_ms=row.duration_ms)
                    span=(execution.plan.spans or {}).get(row.id)
                    if span:
                        cmd.update(url=f'/api/tutor/audio/{row.id}?start_ms={span[0]}&end_ms={span[1]}',
                                   start_ms=span[0],duration_ms=span[1]-span[0],text=execution.plan.target_text)
            elif cmd['kind'] in {'redemonstrate','explain','rephrase'} and tts.enabled():
                pcm=await asyncio.to_thread(lambda:b''.join(tts.stream_pcm(cmd['text'])))
                if execution is not self.execution or execution.status in {'cancelled','interrupted','failed'} or self.turn.cancelled:return
                with SessionLocal() as db:
                    row=save_sentence(db,execution.plan.id,execution.index,cmd['text'],pcm,tts.PCM_RATE,
                                      self.ctx.conversation_id,self.ctx.source_message_id)
                    bind_reply(db,execution.plan.id,self.message_id);db.commit()
                    cmd.update(url=f'/api/tutor/audio/{row.id}',sentence_id=row.id,duration_ms=row.duration_ms)
            self.sent_at=time.monotonic() if cmd['kind']!='wait' else None
            await self.bridge.send('tutor_step',self.turn,**cmd)
            return

    async def acknowledge(self, control):
        async with self.action_lock:
            execution=self.execution
            if not execution or control.get('plan_id')!=execution.plan.id:return
            if execution.ack(control.get('step_id'),control.get('revision'),control.get('status')):
                await self.advance()
