RECORD_RULES = '''
## 开发版 GAP 证据规则（优先于旧版的追问计数、强制记录及掌握规则）
只有用户真实困难或明确要求记住/练习的英语目标进入 items。纯拓展不要入库；
用户用中文问生活事实不意味着他不会用英语表达！“为什么电池天冷掉电快”
是科学问题，“展会明天几点开始”是事实问题，两者 items=[]；
不能把它们改写成“用户想知道英语怎么说”或推测隐含词义困惑。
即使之前AI说了英文，仍按用户真实问题区分内容求助与语言求助。
“这个 freezing 带我练一下”是明确 enroll，必须记录这个英语目标，
不必等他说错或问两遍；“只练这次不用记”则不进入后续复习。
用户说“昨天讲过但想不起来”不能因此跳过：给出了匹配的旧GAP就输出
reviews 的明确困难；没有提供匹配旧GAP则在 items 记录实际求助目标，
不要假定数据库里已经有它。不得臆造一个未提供的 gap_id。
请求“记住我的偏好/语速”不是英语目标。深入追问不等于忘记，追问次数不代表掌握。
同一问题连续追问合一条；不同义项/理解与听力困难不能因词相同合并。
每个 item 必须增加 learning 对象：
{"source_id":用户消息ID,"quote":"该用户的原话","context_ids":[理解该话所需的上下文消息ID],
 "target":"具体知识目标或义项","intent":"difficulty|error|followup|exploration|enroll|control|unknown",
 "outcome":"explained|shadowed|hinted|independent|transfer|fail|unassessed",
 "context_signature":"真实场景的短标签，如commute；同场景换措辞仍用同标签",
 "problem_quote":"明确错误的用户原文，否则空串","heard_without_text":false}
source_id 必须是本次待整理的用户消息。context_ids 可引用之前已整理的上下文，
编号用 JSON 整数，例如 "source_id":2,"context_ids":[1]；不要写成 "[2]"。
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
    return '\n消息来源（只用这些整数ID，不猜）:\n'+'\n'.join(
        f'message_id={m.id} {m.role}: {text_of(db,m)}' for m in messages if not m.deleted_at)


def validate_payload(data):
    from pydantic import ValidationError
    from .contracts import EvidenceDraft
    from ..llm import LLMError
    try:
        if not isinstance(data,dict):
            raise ValueError('Expected an object')
        for group in ('items','reviews'):
            rows=data.get(group) or []
            if not isinstance(rows,list):raise ValueError('Expected a list')
            for row in rows:
                if not isinstance(row,dict):raise ValueError('Expected an evidence record')
                # Persist normalized values: source filtering happens before the
                # DB evidence validator and must not silently drop string IDs.
                row['learning']=EvidenceDraft.model_validate(row.get('learning')).model_dump()
    except (ValidationError,ValueError,TypeError) as error:
        raise LLMError('整理结果缺少可靠来源字段，未写入学习记录') from error
    return data
