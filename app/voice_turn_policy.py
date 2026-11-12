"""Developer voice turn policy. Never imported by the frozen stable Bridge."""
import json
import re

RULES = '''
对话接话规则：程序会告知实际播报状态；生成完文本不代表用户已经听完。
播报期间的嗯、额等附和不请求新回答；但在等待用户回答时，Yes/No/嗯可以是有效答案。
用户明显提出问题或求助就直接简短回答，不需要调用等待工具。
用户明确说让我想一下、先别告诉我时，调用 give_turn_space(kind=thinking)，不要抢着回答。
用户说“你继续”“接着说”“go on”是在要求你回答，不能调用等待工具。不能仅根据之前的对话推断用户此刻仍想等待。
用户只说了半句话、明显在寻找表达且未要求立即帮助时，调用 give_turn_space(kind=searching,hint=一句简短提示)。
例如用户说“My electric bike, um...”或“I would like to, um...”，必须用 searching 工具，不要只回复 Take your time。
示例：My electric bike, um... → give_turn_space(kind=searching,hint="你想说电动车发生了什么？可以先用中文描述。")。
程序会先给用户思考时间；若用户继续，提示会取消。hint 只基于已有语境，不猜没说出的事实；不确定就简短询问想描述什么。
不要把语法不标准但意思完整的句子当作卡住；不要对普通短回答调用等待工具。
只在确有上述需要时使用 give_turn_space，不能同时调用其他工具，不附加开场白。
停顿不是英语能力证据，不因为等待或求助提示添加 GAP/复习通过标记；不定时催促安静的用户。
'''

TOOL = {'type':'function','function':{'name':'give_turn_space',
    'description':'Give the learner room to finish an unfinished thought, or silently honor an explicit request to think. Do not use for complete utterances, short answers, or direct help requests.',
    'parameters':{'type':'object','additionalProperties':False,
        'properties':{'kind':{'type':'string','enum':['thinking','searching']},
                      'hint':{'type':'string','maxLength':240}},'required':['kind']}}}


def thinking_requested(text):
    value=text.strip().lower()
    if re.search(r'怎么说|如何说|翻译|translate|how (?:do|can|to)|不要等|不用等|别等|直接告诉|don.t wait',value):
        return False
    return bool(re.search(r'等我想|让我想|先别告诉|先不要告诉|别急着告诉|let me think|give me (?:a moment|a second|some time) to think|don.t tell me yet',value))


def turn_space(calls):
    selected=[c for c in calls if c.get('name')=='give_turn_space']
    if not selected:return None
    if len(calls)!=1:raise ValueError('Ambiguous turn-space action')
    value=json.loads(selected[0].get('arguments',''))
    if not isinstance(value,dict) or set(value)-{'kind','hint'} or value.get('kind') not in {'thinking','searching'}:
        raise ValueError('Invalid turn-space action')
    hint=value.get('hint','')
    if not isinstance(hint,str) or len(hint)>240:raise ValueError('Invalid turn-space hint')
    # This action must never inject learning/review/media control markers.
    if '[' in hint or ']' in hint:raise ValueError('Unexpected marker in hint')
    if value['kind']=='searching' and not hint.strip():raise ValueError('Missing hint')
    return value['kind'],hint.strip(),selected[0].get('call_id')

