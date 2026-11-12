RECORD_RULES = '''
## 开发版 GAP 证据规则（优先于旧版的追问计数、强制记录及掌握规则）
只有用户真实困难或明确要求记住/练习的英语目标进入 items。纯拓展不要入库；
请求“记住我的偏好/语速”不是英语目标。深入追问不等于忘记，追问次数不代表掌握。
同一问题连续追问合一条；不同义项/理解与听力困难不能因词相同合并。
每个 item 必须增加 learning 对象：
{"source_id":用户消息ID,"quote":"该用户的原话","context_ids":[理解该话所需的上下文消息ID],
 "target":"具体知识目标或义项","intent":"difficulty|error|followup|exploration|enroll|control|unknown",
 "outcome":"explained|shadowed|hinted|independent|transfer|fail|unassessed",
 "context_signature":"真实场景的短标签，如commute；同场景换措辞仍用同标签",
 "problem_quote":"明确错误的用户原文，否则空串","heard_without_text":false}
source_id 必须是本次待整理的用户消息。context_ids 可引用之前已整理的上下文，
例如之前拓展、现在用户明确说“那个我想记住”。指代无法定位就 skipped，不猜。
讲解/追问/用户说懂了=explained；刚给答案再照说=shadowed；用提示才完成=hinted；
自主用对才 independent；实质新场景用对才 transfer。
换个正确表达、没有接话、模型先给答案、播放没听到、转写可疑=unassessed，不是fail。
明确想不起或实际尝试中的目标错误才fail。错误证据需 problem_quote 对应本句纠错；
询问用法不是尝试失败。没有实际原声播放及理解证据，不声明独立听力成功。
别为一段练习里的每次小错制造多个学习失败。
reviews 每项也增加同格式 learning；quote/source_id 指向实际用户尝试，
仅这个目标有证据才评价。AI自己说了目标不证明用户掌握。
'''


def source_block(db,messages):
    from .evidence import text_of
    return '\n消息来源（只用这些ID，不猜）:\n'+'\n'.join(
        f'[{m.id}] {m.role}: {text_of(db,m)}' for m in messages if not m.deleted_at)
