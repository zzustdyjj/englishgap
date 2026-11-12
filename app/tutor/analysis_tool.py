"""Resolve model references to account-owned audio; paths never come from a tool argument."""
from pydantic import BaseModel,ConfigDict,Field
from typing import Literal
from sqlalchemy import select
from ..db import SessionLocal
from ..models import Message
from .audio import AudioTargetRef,resolve_audio_target
from .audio_analysis import AudioAnalysisRequest,analyze_audio,confirm_transcript
from .evidence import LearningEvent,record_learning_event
from .features import feature_enabled


class AnalysisArgs(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    purpose: Literal['listening_explanation','pronunciation_check','transcript_confirmation','confirm_transcript']
    target: Literal['last_heard','current_user','previous_user']='last_heard'
    message_id: int|None=None
    requested_aspects: list[str]=Field(default_factory=list,max_length=12)
    analysis_id: str|None=None
    candidate: str|None=None


TOOL={'type':'function','name':'analyze_audio','description':'仅在用户明确要求时分析实际录音。听不懂AI刚才的话用listening_explanation/last_heard；要求检查自己的重音语调用pronunciation_check；怀疑转写错误用transcript_confirmation。一般文字解释不调用。用户之后明确确认某个转写候选才用confirm_transcript，禁止擅自确认。',
      'parameters':{'type':'object','additionalProperties':False,'required':['purpose'],'properties':{
          'purpose':{'type':'string','enum':['listening_explanation','pronunciation_check','transcript_confirmation','confirm_transcript']},
          'target':{'type':'string','enum':['last_heard','current_user','previous_user']},
          'message_id':{'type':'integer','description':'Only when user explicitly selects a message; never guess'},
          'requested_aspects':{'type':'array','items':{'type':'string'},'maxItems':12},
          'analysis_id':{'type':'string','description':'Only confirm_transcript; use the actual earlier analysis id'},
          'candidate':{'type':'string','description':'Only confirm_transcript; exactly the user confirmed earlier candidate'}}}}


def execute(raw,ctx):
    args=AnalysisArgs.model_validate(raw)
    with SessionLocal() as db:
        from . import coaching
        if not (feature_enabled(db,'voice_evidence') or coaching.enabled()):raise ValueError('Audio evidence is disabled')
        if args.purpose=='confirm_transcript':
            row=confirm_transcript(db,args.analysis_id,args.candidate,ctx.source_message_id);db.commit()
            return '已保留原始转写，并另外记下你确认的内容：'+row.resolved_transcript
        if args.analysis_id is not None or args.candidate is not None:raise ValueError('Unexpected confirmation fields')
        if args.message_id:
            target=f'user:{args.message_id}'
        elif args.target=='current_user':target=f'user:{ctx.source_message_id}'
        elif args.target=='previous_user':
            src=db.scalar(select(Message).where(Message.conversation_id==ctx.conversation_id,Message.role=='user',
                    Message.id<ctx.source_message_id,Message.deleted_at.is_(None),Message.audio_path.is_not(None)).order_by(Message.id.desc()).limit(1))
            if not src:raise ValueError('No previous user recording')
            target=f'user:{src.id}'
        else:
            resolved=resolve_audio_target(db,AudioTargetRef(),ctx.device_id,ctx.call_id,ctx.conversation_id)
            target=resolved.sentence_ids[0]
        result=analyze_audio(db,AudioAnalysisRequest(args.purpose,target,tuple(args.requested_aspects),ctx.source_message_id,ctx.conversation_id))
        if args.purpose=='pronunciation_check' and result.claims:
            record_learning_event(db,LearningEvent(result.analysis_id,'explained',ctx.source_message_id,
                                  audio_ref=int(target[5:]),consent_scope='explicit',origin='pronunciation'))
        db.commit()
        sections=[*result.claims,result.uncertainty]
        if result.transcript_candidates:
            sections+=['可能的转写：'+' / '.join(result.transcript_candidates),'请你确认，原始识别暂不改动。',f'分析编号：{result.analysis_id}']
        return '\n'.join(s for s in sections if s) or '这段录音没有足够可靠的分析结果，可以重新录一句。'
