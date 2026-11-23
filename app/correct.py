"""纠错：把用户英文里的错误和不地道之处直接标在原句上，不讲解。

和回答同时进行：模型给出要改的片段（从原句原样复制）和改法，程序在原句里找到位置存下来，
前端据此画线——错误用红线划掉并补上正确的，不地道用蓝色波浪线并给出地道说法；语音里说的中文划掉、写上英文。
另外给出 english：表达用户意思的一句完整、正确的英文，用来「练这句」。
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
    """打字：至少有两个英文词才检查（纯中文、只问一个单词的不检查）。
    语音：说了中文也要查，要把整句变成英文。"""
    if spoken and _CJK.search(text or ""):
        return True
    return len(_WORD.findall(text or "")) >= 2


def check(text: str | None, context: str | None = None, spoken: bool = False) -> dict | None:
    """返回 {"edits": [...], "english": "完整的英文句子"}（没问题时 edits 为空）；不需要检查或模型出错时返回 None。
    spoken：语音输入，中文部分也换成英文（type=zh），前端划掉中文、写上英文。"""
    if not needs_check(text, spoken):
        return None
    prompt = (f"上一句 AI 说的话（只作上下文，不检查）：\n{context[:400]}\n\n" if context else "") + f"学习者的消息：\n{text}"
    system = CORRECT_SYSTEM + ("\n\n" + CORRECT_SPOKEN if spoken else "")
    try:
        data = llm.parse_json(llm.complete([
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]))
    except llm.LLMError:
        return None
    out = {"edits": locate(text, data.get("edits"), spoken)}
    english = str(data.get("english") or "").strip()
    if english and not _CJK.search(english):
        out["english"] = english[:1000]
    return out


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
        kind = e.get("type") if e.get("type") in ("style", "zh") else "error"
        if kind == "zh" and not spoken:
            continue
        if kind != "zh" and sum(x["type"] != "zh" for x in out) >= MAX_EDITS:
            continue
        if not original or not replacement or original == replacement or (kind == "style" and styles >= MAX_STYLE):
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
