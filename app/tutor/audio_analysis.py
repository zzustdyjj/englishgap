"""Opt-in guidance grounded in an owned recording. ASR alternatives never overwrite speech."""
from dataclasses import dataclass,asdict
import re
import uuid
import wave
from sqlalchemy import update
from .. import config,llm,clips
from ..models import Message
from .models import AudioAnalysis,WordAlignment,TranscriptConfirmation
from .audio import checked_sentence


@dataclass(frozen=True)
class AudioAnalysisRequest:
    purpose: str
    target_audio_id: str
    requested_aspects: tuple[str,...]
    consent_source_message_id: int
    conversation_id: int


@dataclass(frozen=True)
class AudioAnalysisResult:
    analysis_id: str
    claims: list
    evidence_spans: list
    uncertainty: str
    transcript_candidates: list


def source_audio(db,request):
    consent=db.get(Message,request.consent_source_message_id)
    if (not consent or consent.deleted_at is not None or consent.role!='user'
            or consent.conversation_id!=request.conversation_id):
        raise ValueError('Missing consent source')
    if request.target_audio_id.startswith('user:'):
        src=db.get(Message,int(request.target_audio_id[5:]))
        if (not src or src.deleted_at is not None or src.role!='user' or not src.audio_path
                or src.conversation_id!=request.conversation_id or src.id>consent.id):
            raise ValueError('Recording does not belong to this request')
        path,text=config.UPLOAD_DIR/src.audio_path,src.text
    else:
        if request.purpose!='listening_explanation':raise ValueError('Pronunciation requires user recording')
        row=checked_sentence(db,request.target_audio_id,request.conversation_id)
        path,text=config.UPLOAD_DIR/row.file_path,row.text
    if not path.is_file() or path.resolve().parent!=config.UPLOAD_DIR.resolve():raise ValueError('Missing recording')
    return path,text


def lock_source(db,message_id,conversation_id):
    # Obtain SQLite's write lock before the fresh existence check and insertion.
    # A concurrent deletion either commits first (rowcount=0) or waits for this transaction.
    result=db.execute(update(Message).where(Message.id==message_id,Message.conversation_id==conversation_id,
                     Message.deleted_at.is_(None),Message.role=='user').values(text=Message.text),
                     execution_options={'synchronize_session':False})
    if result.rowcount!=1:raise ValueError('Source was removed during the operation')
    db.expire_all()


def analyze_audio(db,request:AudioAnalysisRequest)->AudioAnalysisResult:
    if request.purpose not in {'listening_explanation','pronunciation_check','transcript_confirmation'}:
        raise ValueError('Unsupported purpose')
    if len(request.requested_aspects)>12 or any(not isinstance(x,str) or len(x)>100 for x in request.requested_aspects):
        raise ValueError('Invalid requested aspects')
    path,text=source_audio(db,request)
    data={'claims':[],'evidence_spans':[],'uncertainty':'','transcript_candidates':[]}
    try:
        with wave.open(str(path)) as wav:
            duration=wav.getnframes()/wav.getframerate()
            if wav.getsampwidth()!=2 or wav.getnchannels()!=1 or not 0<duration<=90:raise ValueError('Unusable recording')
        instructions='''你分析的是随消息附带的实际录音，只回答明确请求的方面。返回JSON：claims（字符串数组）、evidence_spans（[{start_ms,end_ms,observation}]）、uncertainty（字符串）、transcript_candidates（字符串数组）。
不能根据文字臆测听到的音。不能把真实说错的语法、漏说的介词改成正确英语并称为识别修复；拿不准要说明。
听音解释区分实际音变与一般可能读法；发音检查不打伪精确分数，不作无录音证据的断言。没有可靠时间不要编造时间戳。
transcript_confirmation 仅建议忠实转写候选，需用户确认；其他目的无需转写候选。'''
        raw=llm.parse_json(llm.complete([{'role':'system','content':instructions},{'role':'user','content':[
            {'type':'text','text':f'任务：{request.purpose}；关注：{list(request.requested_aspects)}；原识别（可能错）：{text}'},llm.audio_part(path)]}],model=config.VOICE_MODEL))
        data['claims']=[x[:1500] for x in raw.get('claims',[])[:8] if isinstance(x,str)]
        data['uncertainty']=str(raw.get('uncertainty',''))[:1500]
        if request.purpose=='transcript_confirmation':
            data['transcript_candidates']=[x[:4000] for x in raw.get('transcript_candidates',[])[:3] if isinstance(x,str) and x.strip()]
        for span in raw.get('evidence_spans',[])[:12]:
            if (isinstance(span,dict) and type(span.get('start_ms')) is int and type(span.get('end_ms')) is int
                    and 0<=span['start_ms']<span['end_ms']<=duration*1000 and isinstance(span.get('observation'),str)):
                data['evidence_spans'].append({k:span[k] for k in ('start_ms','end_ms','observation')})
    except Exception:
        data={'claims':[],'evidence_spans':[],'uncertainty':'这次没能可靠分析这段录音，暂不判断发音或改动转写；可以重新录一句。','transcript_candidates':[]}
    lock_source(db,request.consent_source_message_id,request.conversation_id)
    source_audio(db,request)  # Fresh source and file checks after the remote operation.
    result=AudioAnalysisResult(uuid.uuid4().hex,**data)
    db.add(AudioAnalysis(id=result.analysis_id,target_audio_id=request.target_audio_id,conversation_id=request.conversation_id,
                        consent_source_message_id=request.consent_source_message_id,purpose=request.purpose,result=asdict(result)))
    db.flush()
    return result


def confirm_transcript(db,analysis_id,resolved,confirmation_message_id):
    row=db.get(AudioAnalysis,analysis_id);confirmation=db.get(Message,confirmation_message_id)
    if (not row or row.purpose!='transcript_confirmation' or not row.target_audio_id.startswith('user:')
            or not confirmation or confirmation.deleted_at is not None or confirmation.role!='user'
            or confirmation.conversation_id!=row.conversation_id or confirmation.id<=row.consent_source_message_id
            or resolved not in row.result.get('transcript_candidates',[])):
        raise ValueError('Requires a later explicit confirmation of a proposed transcript')
    src=db.get(Message,int(row.target_audio_id[5:]))
    if not src or src.deleted_at is not None:raise ValueError('Recording unavailable')
    old=db.get(TranscriptConfirmation,analysis_id)
    if old:
        if old.resolved_transcript!=resolved:raise ValueError('Conflicting confirmation')
        return old
    result=TranscriptConfirmation(analysis_id=analysis_id,source_message_id=src.id,
            confirmation_message_id=confirmation.id,original_transcript=src.text,resolved_transcript=resolved)
    db.add(result);db.flush()
    from ..gap_learning.evidence import invalidate_sources
    invalidate_sources(db,[src.id],'edited')
    from ..gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        src.record_batch_id=None
    return result


def words(text):return re.findall(r"[a-z]+(?:'[a-z]+)?|[\u4e00-\u9fff]",text.casefold())


def align_words(db,audio_id):
    row=checked_sentence(db,audio_id)
    cached=db.get(WordAlignment,audio_id)
    if cached:return cached.tokens
    if not clips.enabled():raise ValueError('No supported word alignment provider')
    pcm,rate=clips._read(row.file_path)
    raw=clips._recognize(pcm,rate)
    tokens=[];previous=0
    for item in raw:
        token=words(item['t']);a,b=round(item['b']*1000),round(item['e']*1000)
        if len(token)!=1 or not previous<=a<b<=row.duration_ms:raise ValueError('Unreliable word boundaries')
        tokens.append({'text':token[0],'start_ms':a,'end_ms':b,'method':'asr_word_timestamp'})
        previous=b
    if [t['text'] for t in tokens]!=words(row.text):raise ValueError('Alignment differs from original sentence')
    db.add(WordAlignment(sentence_id=audio_id,tokens=tokens));db.flush()
    return tokens


def quote_span(tokens,quote):
    query=words(quote);hay=[t['text'] for t in tokens]
    matches=[i for i in range(len(hay)-len(query)+1) if hay[i:i+len(query)]==query] if query else []
    if len(matches)!=1:raise ValueError('Quote missing or ambiguous')
    i=matches[0];return max(0,tokens[i]['start_ms']-40),tokens[i+len(query)-1]['end_ms']+40
