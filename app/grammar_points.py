"""固定的语法 / 用法点清单。

用户的错误按“类型”归到这里的某一项，每一项就是一个语法单元（规范键为 "语法:<名称>"）。
清单固定，才能保证同一类错误在不同对话里落到同一个单元上，跨对话计数才可靠。
清单里没有的，模型写成 "其他:<简短描述>"。
"""

GRAMMAR_POINTS = [
    # 时态与动词形式
    "时态-叙述过去用过去式",
    "时态-现在完成时",
    "时态-进行时",
    "时态-将来的表达",
    "主谓一致-第三人称单数",
    "主谓一致-单复数",
    "系动词be不能省略",
    "被动语态",
    "情态动词后接动词原形",
    "动词+to do",
    "动词+doing",
    "使役/感官动词+动词原形",
    "及物与不及物动词",
    "不规则动词变化",
    # 名词、冠词、代词
    "冠词-a/an泛指",
    "冠词-the特指",
    "冠词-不该用冠词",
    "名词复数",
    "可数与不可数名词",
    "代词-主格与宾格",
    "代词-物主代词",
    # 介词
    "介词-时间(in/on/at)",
    "介词-地点",
    "介词-固定搭配",
    # 句子结构
    "疑问句语序",
    "间接疑问句语序",
    "宾语从句",
    "定语从句",
    "连词使用(because/so/but)",
    "否定句结构",
    "There be句型",
    "比较级与最高级",
    "语序-修饰语位置",
    # 词汇与表达
    "词性误用",
    "形容词与副词混用",
    "近义词混淆",
    "搭配不当",
    "中式表达",
    "漏词",
    "多余用词",
]

# 容易混淆的项附上说明和例子，帮模型归类一致
GRAMMAR_HINTS = {
    "时态-叙述过去用过去式": "yesterday、last week 等已经发生的事用过去式：I went / I borrowed",
    "主谓一致-第三人称单数": "he/she/it 后的一般现在时动词加 s：she likes",
    "系动词be不能省略": "形容词、名词作表语时要有 be：I am happy，不能说 I happy",
    "情态动词后接动词原形": "只用于 can/could/should/must/will/would/may/might 后：can go。want、need 不是情态动词",
    "动词+to do": "want/need/plan/hope/decide/try 等后面接动词要加 to：want to know、want to split",
    "动词+doing": "enjoy/finish/mind/suggest/keep 等后面接 doing：enjoy reading",
    "冠词-a/an泛指": "第一次提到、不特指的单数可数名词用 a/an：a restaurant",
    "冠词-the特指": "双方都知道是哪一个时用 the：the book I bought",
    "漏词": "漏掉了某个词，且不属于上面任何一类时才用",
    "中式表达": "语法没错，但按中文直译、英语里不这么说",
}

GRAMMAR_PREFIX = "语法:"
OTHER_PREFIX = "其他:"


def normalize_point(point: str) -> str:
    """把模型给出的语法点规范成清单中的名称；不在清单里的归为“其他:…”。"""
    point = (point or "").strip()
    for prefix in (GRAMMAR_PREFIX, OTHER_PREFIX):
        point = point.removeprefix(prefix).strip()
    # 模型有时会把说明一起抄进来，如“动词+to do（want/need…）”：开头是清单中的名称就算这一项
    for known in sorted(GRAMMAR_POINTS, key=len, reverse=True):
        if point == known or point.startswith((known + "（", known + "(", known + " ")):
            return known
    return f"{OTHER_PREFIX}{point}" if point else f"{OTHER_PREFIX}未分类"


def prompt_list() -> str:
    return "\n".join(f"- {p}" + (f"（{GRAMMAR_HINTS[p]}）" if p in GRAMMAR_HINTS else "") for p in GRAMMAR_POINTS)
