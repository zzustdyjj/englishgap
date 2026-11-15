"""Iris 回复里的“暗号”（设计方案 v1 第 1.2 节）：app 看到后执行对应动作，暗号本身不读出来、不显示。

- [复习:12]   专门复习时开始问第 12 条 GAP（整理时据此判这一题答得怎么样）
- [播放:12]   播放第 12 条 GAP 当时的原音（听力类）
- [确认结束?] 用户说先这样、晚安：Iris 说完话就睡着（整理每晚自动做）
- 精听（首页上的视频窗和进度条）：
  - [放:3.6-5.2]   放素材原声的这几秒（正常速度）
  - [慢放:3.6-5.2] 同上，慢速
  - [继续]         从用户停下的地方接着往下放
  - [收起]         这段听完了：说完回顾就收起视频窗和进度条
  - [收起视频]     先不听了（先聊别的）：视频窗缩成顶部一条细条，进度保留
  - [打开视频]     接着听收起着的那个；[打开视频:12] 打开第 12 份精听资料（最近 7 天听过的）
- [GAP:单词:lowball] 这一轮在解决的学习点（类别 + 英文）：屏幕上出个“已记”小标签。
  只是候选，每晚整理时以对话为准

消息里存的是带暗号的原文（整理模型据此知道哪条是专门复习问到的），发给前端前去掉。

回答的最后一段可以是拓展（搭配、更多例句、易混词），以单独一行的“拓展：”开头：卡片里折叠，语音不读。
"""

import re

CATEGORIES = ("单词", "表达", "语法", "发音", "听力", "语用")

PATTERN = re.compile(r"\[\s*(复习|播放)\s*[:：]\s*(\d+)\s*\]|\[\s*确认结束\s*[?？]?\s*\]"
                     r"|\[\s*(放|慢放)\s*[:：]\s*(\d+(?:\.\d+)?)\s*[-–~～]\s*(\d+(?:\.\d+)?)\s*\]"
                     r"|\[\s*(继续|收起)\s*\]"
                     r"|\[\s*GAP\s*[:：]\s*(" + "|".join(CATEGORIES) + r")\s*[:：]\s*([^\[\]\n]{1,60}?)\s*\]"
                     r"|\[\s*(收起视频|打开视频)\s*(?:[:：]\s*(\d+))?\s*\]")
_KINDS = {"复习": "review", "播放": "play"}
SLOW_RATE = 0.7
_LEGACY_GAP_TEXT = re.compile(r"\[\s*GAP\s*[:：][^\[\]\r\n]*\]", re.IGNORECASE)

# 拓展段的开头：单独一行的“拓展：”（也认“【拓展】”“**拓展**：”“### 拓展”）
EXTRA = re.compile(r"(?:^|\n)[ \t>#*]*(?:【拓展】|拓展[ \t]*(?:\*\*)?[ \t]*(?:[:：]|(?=\n)))")


def parse(text: str | None) -> list[dict]:
    out = []
    for m in PATTERN.finditer(text or ""):
        if m.group(1):
            out.append({"kind": _KINDS[m.group(1)], "gap_id": int(m.group(2))})
        elif m.group(3):
            start, end = float(m.group(4)), float(m.group(5))
            out.append({"kind": "clip", "start": min(start, end), "end": max(start, end),
                        "rate": SLOW_RATE if m.group(3) == "慢放" else 1.0})
        elif m.group(6):
            out.append({"kind": "resume" if m.group(6) == "继续" else "close_listen"})
        elif m.group(7):
            out.append({"kind": "gap", "category": m.group(7), "text": m.group(8).strip()})
        elif m.group(9):
            if m.group(9) == "收起视频":
                out.append({"kind": "listen_mini"})
            else:
                out.append({"kind": "listen_open", "material_id": int(m.group(10)) if m.group(10) else None})
        else:
            out.append({"kind": "confirm_end"})
    return out


def added(before: str | None, after: str | None) -> list[dict]:
    """按出现次数找新增动作，保留新回复里的顺序；兜底动作可能补在开头。"""
    remaining = parse(before)
    out = []
    for marker in parse(after):
        if marker in remaining:
            remaining.remove(marker)
        else:
            out.append(marker)
    return out


def strip(text: str | None) -> str:
    cleaned = re.sub(r"[ \t]{2,}", " ", PATTERN.sub("", text or "")).strip()
    return _LEGACY_GAP_TEXT.sub("", cleaned).strip()


def review_ids(text: str | None) -> list[int]:
    return [m["gap_id"] for m in parse(text) if m["kind"] == "review"]


def gaps(text: str | None) -> list[dict]:
    """Iris 当场标出的学习点（候选）。"""
    return [m for m in parse(text) if m["kind"] == "gap"]


def split_extra(text: str | None) -> tuple[str, str]:
    """(主体, 拓展)。没有拓展段时拓展为空。"""
    text = text or ""
    m = EXTRA.search(text)
    if not m:
        return text.strip(), ""
    return text[:m.start()].strip(), text[m.end():].strip()
