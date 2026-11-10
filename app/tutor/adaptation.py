import json
from dataclasses import dataclass


@dataclass(frozen=True)
class TtsCapabilities:
    rate_range: tuple | None = None
    supports_style: bool = False
    supports_word_times: bool = False


def tts_capabilities() -> TtsCapabilities:
    # Current provider adapter has no verified rate/style/alignment controls.
    return TtsCapabilities()


def build_adaptation_rules(profile) -> str:
    if not profile.values:
        return ''
    values = {k: v for k, v in profile.values.items() if k != 'speech_rate'}
    return ('\n\n## 用户明确指定的当前要求\n' + json.dumps(values, ensure_ascii=False) +
            '\n本轮最新要求优先于历史画像。vocabulary=common用常见词；balanced自然常用；advanced可用进阶词。'
            'sentence_style控制句子长短与讲解细度；explanation_language控制解释语言；hint_level控制提示程度。'
            '不要据此声称用户有某个CEFR等级或精确词汇量。发音检查仍须用户所指的实际录音。'
            '\n语速由播放层执行，不通过添加“我会放慢”之类话语代替实际控制。')
