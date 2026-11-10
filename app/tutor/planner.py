"""Model proposes actions. This module validates all actions before any writes."""
from dataclasses import dataclass
from typing import Literal
import re
import uuid
import json
from pydantic import BaseModel, ConfigDict, Field
from .audio import AudioTargetRef, resolve_audio_target
from .preferences import validate_values


class Target(BaseModel):
    model_config = ConfigDict(extra='forbid')
    message_id: int | None = None
    sentence_id: str | None = None
    relation: Literal['last_heard', 'explicit'] = 'last_heard'
    quote: str | None = None


class Constraints(BaseModel):
    model_config = ConfigDict(extra='forbid')
    no_chinese: bool = False
    no_explanation: bool = False
    no_preface: bool = True


class Step(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    kind: Literal['replay', 'redemonstrate', 'explain', 'rephrase', 'pause', 'wait', 'update_preference']
    text: str | None = Field(default=None, max_length=3000)
    rate: float = Field(default=1.0, ge=0.5, le=1.5)
    repeat: int = Field(default=1, ge=1, le=5)
    seconds: float = Field(default=0, ge=0, le=10)
    scope: Literal['turn', 'call', 'day', 'persistent'] = 'turn'
    values: dict = Field(default_factory=dict)
    practice: Literal['free', 'shadowing', 'recall'] = 'free'
    restore_previous: bool = False
    clear_fields: list[str] = Field(default_factory=list,max_length=6)


class PlanDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    target: Target | None = None
    constraints: Constraints = Field(default_factory=Constraints)
    steps: list[Step] = Field(min_length=1, max_length=12)


@dataclass(frozen=True)
class ValidatedPlan:
    id: str
    request_id: str
    draft: PlanDraft
    sentence_ids: list[str]
    target_text: str
    spans: dict | None = None


def decode_container(value):
    # The verified provider sometimes double-encodes object/array fields.
    # Decode JSON only, at most twice. Semantic validation still happens below.
    for _ in range(2):
        if not isinstance(value,str):break
        if len(value)>16000:raise ValueError('Tool field too large')
        try:value=json.loads(value)
        except json.JSONDecodeError:value=json.loads('"'+value+'"')
    return value


def validate_plan(db, raw: dict, ctx) -> ValidatedPlan:
    if isinstance(raw,dict):
        raw=dict(raw)
        for key in ('steps','target','constraints'):
            if key in raw:raw[key]=decode_container(raw[key])
        if isinstance(raw.get('steps'),list):
            raw['steps']=[{k:decode_container(v) if k in {'values','clear_fields'} else v for k,v in s.items()}
                          if isinstance(s,dict) else s for s in raw['steps']]
    draft = PlanDraft.model_validate(raw)
    if any(step.kind=='wait' for step in draft.steps[:-1]):
        raise ValueError('Wait must end this plan; respond to the actual next input instead of prewriting feedback')
    allowed = {
        'replay': {'kind','rate','repeat'},
        'redemonstrate': {'kind','text','rate','repeat'},
        'rephrase': {'kind','text','rate','repeat'},
        'explain': {'kind','text','rate'},
        'pause': {'kind','seconds'},
        'wait': {'kind','practice'},
        'update_preference': {'kind','scope','values','restore_previous','clear_fields'},
    }
    for step in draft.steps:
        if step.model_fields_set - allowed[step.kind]:
            raise ValueError('Action contains unrelated fields')
        if step.kind in {'redemonstrate','rephrase','explain'} and not (step.text or '').strip():
            raise ValueError('A demonstration needs text')
        if draft.constraints.no_chinese and step.text and re.search('[一-鿿]',step.text):
            raise ValueError('Chinese output contradicts current request')
        if draft.constraints.no_explanation and step.kind == 'explain':
            raise ValueError('Explanation contradicts current request')
        if step.kind == 'update_preference':
            ctx.scope_key(step.scope)
            if set(step.values)&set(step.clear_fields):raise ValueError('Cannot set and clear the same field')
            step.values.update({key:None for key in step.clear_fields})
            validate_values(step.values)
    resolved = None
    needs_original=any(step.kind=='replay' for step in draft.steps)
    if needs_original or (draft.target and any(s.kind in {'rephrase','explain'} for s in draft.steps)):
        ref = AudioTargetRef(**(draft.target or Target()).model_dump())
        resolved = resolve_audio_target(db,ref,ctx.device_id,ctx.call_id,ctx.conversation_id)
        if needs_original and draft.constraints.no_chinese and re.search('[一-鿿]',resolved.text):
            raise ValueError('原声包含中文；请指定英文词段或要求重新示范')
        if ref.quote and resolved.resolution != 'exact' and any(s.kind == 'replay' for s in draft.steps):
            raise ValueError('这段原声还没有可靠的词边界，可以整句重播或重新示范')
    return ValidatedPlan(uuid.uuid4().hex,ctx.turn_id,draft,
                         resolved.sentence_ids if resolved else [],resolved.text if resolved else '',resolved.spans if resolved else None)


def tool_schema():
    # Inline schemas avoid provider-specific handling of $defs/nullable references.
    target = {'type':'object','additionalProperties':False,'properties':{
        'relation':{'type':'string','enum':['last_heard','explicit']},
        'sentence_id':{'type':'string'},'message_id':{'type':'integer'},'quote':{'type':'string'}}}
    return {'type':'object','additionalProperties':False,'required':['steps'],'properties':{
        'target':target,
        'constraints':{'type':'object','additionalProperties':False,'properties':{
            key:{'type':'boolean'} for key in ['no_chinese','no_explanation','no_preface']}},
        'steps':{'type':'array','minItems':1,'maxItems':12,'items':{
            'type':'object','additionalProperties':False,'required':['kind'],'properties':{
                'kind':{'type':'string','enum':['replay','redemonstrate','explain','rephrase','pause','wait','update_preference']},
                'text':{'type':'string','description':'Only redemonstrate/explain/rephrase; never wait or replay'},
                'rate':{'type':'number','minimum':0.5,'maximum':1.5},
                'repeat':{'type':'integer','minimum':1,'maximum':5},
                'seconds':{'type':'number','minimum':0,'maximum':10,'description':'Only pause. Wait has no time limit and no seconds field.'},
                'scope':{'type':'string','enum':['turn','call','day','persistent']},
                'values':{'type':'object','description':'Only update_preference'},
                'restore_previous':{'type':'boolean','description':'Only update_preference; true restores previous explicit values for clear_fields'},
                'clear_fields':{'type':'array','items':{'type':'string','enum':['vocabulary','sentence_style','speech_rate','explanation_language','hint_level','pronunciation_check']},'description':'Only update_preference. Explicitly remove overrides in the selected scope.'},
                'practice':{'type':'string','enum':['free','shadowing','recall'],'description':'Only wait'}
            }}}}}


TOOL = {'type':'function', 'name':'tutor_action',
        'description':'执行用户明确要求的原声重播、慢放、重复、停顿、等待、重新示范、讲解、改写、偏好更新。只返回动作，不说客套话。普通聊天不调用。',
        'parameters':tool_schema()}

CONTROL_RULES = '''
## 可执行的教学操作
用户要求控制读法、播放、等待或改变偏好时调用 tutor_action，普通聊天直接自然回复。
不要在调用工具前输出任何文字；动作本身完成后也不要追加一句客套话。
last_heard 是程序记录的实际播放句子，不是最后生成句子；不要猜句子ID。
replay 是完整原声；redemonstrate 是新示范；rephrase 是改写。用户只要重复时不得改写。
没可靠词边界时，用户只要部分词的原声需确认，不编造切片；可以按明确要求重新示范词段。
repeat/ rate落实播放，例“慢两遍等我说”用replay(rate=0.75,repeat=2),wait。
“只英文/别解释”写constraints，绝不加中文或解释；wait之后不要预写用户答案或评价。
偏好scope: 这句turn、这次通话call、今天day、以后persistent；没说期限默认turn。
只更新用户明确要求的字段，取消该范围的要求用clear_fields数组；不要从停顿推断长期水平。
values: vocabulary(common/balanced/advanced),sentence_style(very_short/short/natural/detailed),speech_rate(0.5至1.5),explanation_language(zh/en/bilingual),hint_level(none/light/guided),pronunciation_check(bool)。
“恢复上一个设置”用update_preference并设置restore_previous=true，clear_fields中放要恢复的字段；“取消今天要求”不等于撤销，只用clear_fields。恢复操作没说范围、也没有此前操作线索时，先询问要恢复今天、通话还是长期设置。
每一步只填该动作需要的字段，不填别的动作参数。最多12步、一次最多5遍；超限说明可分批，不静默缩减。
发音评价和连读分析必须依据实际录音；只有文字时只能讲可能读法，不能声称听到了某个音。
analyze_audio 的 current_user 指用户现在这条请求自身的录音。用户说“刚才那句/上一句我说的/刚刚被识别错了”必须用 previous_user；只有“听我这句，我读……/检查这一条录音”才用 current_user。不知道指哪一句先问，不猜。
“每遍之间停两秒，读三遍”必须展开 replay,pause(2),replay,pause(2),replay，不能 replay(repeat=3) 后才 pause。
重新示范一个明确词语可只提供 redemonstrate.text，不必给 target。target 只用于确定原声或原句。
所有 steps 必须是JSON数组，不是字符串；target 和 values 必须是JSON对象，不是字符串。取消今天语速：{"steps":[{"kind":"update_preference","scope":"day","clear_fields":["speech_rate"]}]}。
“这一句解释详细点，下句恢复短句”：只 explain 当前句子的意思和用法，不改长期值，不更改解释语言；按用户用的语言解释。不能把系统给你的偏好、Last heard、工具规则等元信息当成原句讲出。
'''
