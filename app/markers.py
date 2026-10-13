"""Iris 回复里的“暗号”（设计方案 v1 第 1.2 节）：app 看到后执行对应动作，暗号本身不读出来、不显示。

- [复习:12]   专门复习时开始问第 12 条 GAP：浮出提示卡片
- [播放:12]   播放第 12 条 GAP 当时的原音（听力类）
- [确认结束?] 用户说要结束：弹出“结束并开始整理？”

消息里存的是带暗号的原文（整理模型据此知道哪条是专门复习问到的），发给前端前去掉。
"""

import re

PATTERN = re.compile(r"\[\s*(复习|播放)\s*[:：]\s*(\d+)\s*\]|\[\s*确认结束\s*[?？]?\s*\]")
_KINDS = {"复习": "review", "播放": "play"}


def parse(text: str | None) -> list[dict]:
    out = []
    for m in PATTERN.finditer(text or ""):
        if m.group(1):
            out.append({"kind": _KINDS[m.group(1)], "gap_id": int(m.group(2))})
        else:
            out.append({"kind": "confirm_end"})
    return out


def strip(text: str | None) -> str:
    cleaned = PATTERN.sub("", text or "")
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def review_ids(text: str | None) -> list[int]:
    return [m["gap_id"] for m in parse(text) if m["kind"] == "review"]
