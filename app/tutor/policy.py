"""Teaching policy is distinct from the model's intent classification."""
from dataclasses import dataclass


@dataclass(frozen=True)
class TurnIntent:
    mode: str = 'unknown'
    evidence_message_id: int | None = None
    explicit_pronunciation: bool = False

    def __post_init__(self):
        if self.mode not in {'casual', 'question', 'audio_control', 'pronunciation', 'assessment', 'unknown'}:
            raise ValueError('Unsupported teaching intent')


@dataclass(frozen=True)
class TeachingPolicy:
    allow_weave: bool
    allow_pronunciation: bool
    correction_scope: str = 'grammar_and_usage'


def teaching_policy(ctx, intent: TurnIntent, waiting: bool = False) -> TeachingPolicy:
    return TeachingPolicy(intent.mode == 'casual' and not waiting,
                          intent.mode == 'pronunciation' and intent.explicit_pronunciation)


RULES = '''
## 私教教学约束（优先于人设和历史画像）
- 接住用户真实生活中的叙述和问题，不自动进入角色扮演或安排课程。
- 日常交流默认不评价用户发音、口音、重音、语调或连读。只有用户明确请求，且提供或指向对应实际录音时才指导；没有音频只能示范读法，不能声称听到了发音错误。
- 原句语法、用词和典型中式表达仍由批注纠错；语音自然接话，不重复读批注，用户追问再解释。
- 正在解答、研究听音、执行重复/慢读或等待作答时，不插入无关复习，不强行追问。
- 区分原声重播、慢放、新示范与改写；不能将改写冒充原句重播。没有执行工具时不要声称已调节语速。
- 单纯要求重播、放慢或停顿，不证明存在知识缺口；照读和跟读不算独立掌握。
'''


def prompt_rules(policy: TeachingPolicy) -> str:
    return RULES + ('\n本轮不织入额外复习。' if not policy.allow_weave else '')
