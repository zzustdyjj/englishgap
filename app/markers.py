"""Iris 回复里的“暗号”（设计方案 v1 第 1.2 节）：app 看到后执行对应动作，暗号本身不读出来、不显示。

- [复习:12]   专门复习时开始问第 12 条 GAP：浮出提示卡片
- [播放:12]   播放第 12 条 GAP 当时的原音（听力类）
- [确认结束?] 用户说先这样、晚安：Iris 说完话就睡着（整理每晚自动做）
- 精听（首页上的视频窗和进度条）：
  - [放:3.6-5.2]   放素材原声的这几秒（正常速度）
  - [慢放:3.6-5.2] 同上，慢速
  - [继续]         从用户停下的地方接着往下放
  - [收起]         这段听完了：说完回顾就收起视频窗和进度条

消息里存的是带暗号的原文（整理模型据此知道哪条是专门复习问到的），发给前端前去掉。
"""

import re

PATTERN = re.compile(r"\[\s*(复习|播放)\s*[:：]\s*(\d+)\s*\]|\[\s*确认结束\s*[?？]?\s*\]"
                     r"|\[\s*(放|慢放)\s*[:：]\s*(\d+(?:\.\d+)?)\s*[-–~～]\s*(\d+(?:\.\d+)?)\s*\]"
                     r"|\[\s*(继续|收起)\s*\]")
_KINDS = {"复习": "review", "播放": "play"}
SLOW_RATE = 0.7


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
        else:
            out.append({"kind": "confirm_end"})
    return out


def strip(text: str | None) -> str:
    cleaned = PATTERN.sub("", text or "")
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def review_ids(text: str | None) -> list[int]:
    return [m["gap_id"] for m in parse(text) if m["kind"] == "review"]
