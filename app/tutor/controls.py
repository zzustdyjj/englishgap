"""Small public action surface; historic plans and audio-analysis output remain readable."""
from copy import deepcopy
from .planner import TOOL as LEGACY_TOOL, decode_container, validate_plan

TOOL=deepcopy(LEGACY_TOOL)
TOOL['description']='仅执行用户明确要求的原声重播（速度、次数）和个人偏好设置、取消、恢复。普通聊天、翻译、讲解、改写直接自然回答，不调用此工具。'
fields=TOOL['parameters']['properties']['steps']['items']['properties']
fields['kind']['enum']=['replay','update_preference']
for field in ('text','seconds','practice'):
    fields.pop(field)

CONTROL_RULES='''
## 可执行操作：仅原声重播与偏好设置
普通聊天、翻译、解释意思、换一种表达直接自然回答，不调用 tutor_action。
tutor_action 只允许 replay、update_preference；不允许重新示范、讲解、改写、停顿或等待步骤。
接话时机由程序判断，不自行安排等待操作。无法执行的播放安排要说明，不声称已经执行。
replay 复用原声，rate 为0.5至1.5，repeat为1至5。last_heard 是实际听到的句子，不是最后生成的句子；不知道目标时先问，不猜ID。
没有可靠词边界时不能凭空截词，可重播整句。用户只要求重复时不得改写。
调用工具前不输出客套话。steps必须是JSON数组，target和values必须是JSON对象。
偏好scope：这句turn、这次通话call、今天day、以后persistent；没说期限默认turn。只保存用户明确要求的字段。
values支持 vocabulary(common/balanced/advanced)、sentence_style(very_short/short/natural/detailed)、speech_rate(0.5至1.5)、explanation_language(zh/en/bilingual)、hint_level(none/light/guided)、pronunciation_check(bool)。
取消某范围设置用clear_fields；恢复上一个设置另设restore_previous=true，不等于恢复默认。取消今天设置后可能仍有长期设置，不承诺所有层都恢复默认。
没说明要清除哪个范围且有歧义时询问。不要从一次停顿、听不清推断长期偏好。
analyze_audio仅在用户明确要求分析实际录音时调用。自己的上一句用previous_user，本条录音用current_user，AI刚才实际播放的句子用last_heard。不知道指哪句先问。
只有文字时不能声称听到了实际发音。转写候选必须由用户确认，不能自行确认。
'''


def validate_control(db,raw,ctx):
    if not isinstance(raw,dict):raise ValueError('Invalid control')
    steps=decode_container(raw.get('steps'))
    if not isinstance(steps,list) or any(not isinstance(s,dict) or s.get('kind') not in ('replay','update_preference') for s in steps):
        raise ValueError('This action is not available')
    return validate_plan(db,raw,ctx)
