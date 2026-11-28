"""纠错：把用户英文里的错误和不地道之处直接标在原句上，不讲解。

和回答同时进行：模型给出要改的片段（从原句原样复制）和改法，程序在原句里找到位置存下来，
前端据此画线——错误用红线划掉并补上正确的，不地道用蓝色波浪线并给出地道说法。中文不算错，不划。
另外给出 english：表达用户意思的一句完整、正确的英文。消息里有中文（纯中文、中英夹杂）时显示在消息下面；
纯英文的消息只在原句上标改正。
用户追问某处改正时，提炼 GAP 会把它当作强证据。
"""

import re

from . import llm
from .prompts import CORRECT_SPOKEN, CORRECT_SYSTEM

MAX_EDITS = 6
MAX_STYLE = 2  # 不地道最多标 2 处，挑最值得学的
_WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")


_CJK = re.compile(r"[㐀-鿿]")


def needs_check(text: str | None, spoken: bool = False) -> bool:
    """每条有字的消息都查：英文部分挑错，整条给出一句英文（english），
    消息下面常驻显示这句英文，能播放、能「练这句」。纯中文的问题也一样翻成英文。"""
    return bool(re.search(r"[A-Za-z㐀-鿿]", text or ""))


def check(text: str | None, context: str | None = None, spoken: bool = False) -> dict | None:
    """返回 {"edits": [...], "english": "完整的英文句子"}（没问题时 edits 为空）；不需要检查或模型出错时返回 None。
    spoken：语音转写的文字，提醒模型别把识别误差当成学习者的错。"""
    if not needs_check(text, spoken):
        return None
    prompt = (f"上一句 AI 说的话（只作上下文，不检查）：\n{context[:400]}\n\n" if context else "") + f"学习者的消息：\n{text}"
    system = CORRECT_SYSTEM + ("\n\n" + CORRECT_SPOKEN if spoken else "")
    has_zh = bool(_CJK.search(text))
    out, messages = None, [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    for _ in range(2):  # 调用失败、JSON 坏了、有中文却没给出英文：再试一次
        try:
            raw = llm.complete(messages)
            data = llm.parse_json(raw)
        except llm.LLMError:
            continue
        if has_zh and (not str(data.get("english") or "").strip() or _CJK.search(str(data.get("english")))):
            messages = messages[:2] + [{"role": "assistant", "content": raw}, {"role": "user", "content":
                       "english 是空的或者里面还有中文。english 必须是完整的英文，中文部分（包括引号里要问的词）都译成英文。重新输出完整 JSON。"}]
        out = {"edits": locate(text, data.get("edits"))}
        english = str(data.get("english") or "").strip()
        if english and not _CJK.search(english):
            out["english"] = english[:1000]
        if out.get("english") or not has_zh:
            break
    return out


def _letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _pattern(s: str) -> str:
    # 单词边界：原文是 “a” 时不能匹配到 have 里的 a
    head = r"(?<![A-Za-z'])" if s[0].isalnum() else ""
    tail = r"(?![A-Za-z'])" if s[-1].isalnum() else ""
    return head + re.escape(s) + tail


def _find(text: str, original: str, taken: list[tuple[int, int]], pos: int) -> tuple[int, int] | None:
    """在原句里找到这段原文：优先在上一处改动之后，且不和已找到的重叠。"""
    variants = dict.fromkeys([original, original.replace("’", "'"), original.replace("'", "’")])
    for flags in (0, re.IGNORECASE):
        for v in variants:
            spans = [m.span() for m in re.finditer(_pattern(v), text, flags)]
            free = [s for s in spans if all(s[1] <= a or s[0] >= b for a, b in taken)]
            if free:
                return next((s for s in free if s[0] >= pos), free[0])
    return None


def locate(text: str, edits, spoken: bool = False) -> list[dict]:
    out: list[dict] = []
    pos, styles = 0, 0
    for e in edits if isinstance(edits, list) else []:
        if not isinstance(e, dict):
            continue
        original = str(e.get("original") or "").strip()
        replacement = str(e.get("replacement") or "").strip()
        # 只标英文里的问题：中文不是错误，不划掉（整条英文放在 english 里）
        kind = "style" if e.get("type") == "style" else "error"
        if e.get("type") == "zh" or _CJK.search(original) or _CJK.search(replacement) or len(out) >= MAX_EDITS:
            continue
        if not original or not replacement or original == replacement or (kind == "style" and styles >= MAX_STYLE):
            continue
        if _letters(original) == _letters(replacement):  # 只动了标点、引号、大小写：聊天里不算错
            continue
        span = _find(text, original, [(x["start"], x["end"]) for x in out], pos)
        if span is None:  # 模型没有原样复制，找不到位置就不标
            continue
        out.append({"type": kind, "start": span[0], "end": span[1], "original": text[span[0]:span[1]],
                    "replacement": replacement})
        pos = span[1]
        styles += kind == "style"
    return sorted(out, key=lambda x: x["start"])


def summary(correction: dict | None) -> str:
    """给模型看的说明：a apple → an apple（错误）；… → …（更地道）。"""
    # 中文换成英文（zh）只是给用户看、练的，不算学习者的错，不交给整理和模型
    edits = [e for e in (correction or {}).get("edits") or [] if e.get("type") != "zh"]
    return "；".join(f"{e['original']} → {e['replacement']}（{'错误' if e['type'] == 'error' else '更地道'}）" for e in edits)
