"""从音频资料里截原声片段：听力卡复习时播放博主说这句话的那几秒，而不是合成音。

资料的原音频按 1 分钟一段保存（Material.audio_chunks）。记录 GAP 时，原句所在那一段（前后多带几秒，
以免句子被切在分段边界上）交给带词级时间戳的实时识别模型，找到原句的起止时间，前后各留 1 秒截出来。
识别结果按分段缓存在 Material.word_times，同一段里的多个 GAP 只识别一次。
"""

import asyncio
import difflib
import json
import logging
import re
import time
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor

from . import config
from .db import SessionLocal
from .models import Encounter, Material
from .voice import write_wav

log = logging.getLogger(__name__)

WS_URL = "wss://dashscope.aliyuncs.com/api-ws/v1/inference/"
MARGIN = 8  # 识别时前后各多带几秒
PAD = 1.0  # 截取时原句前后各留几秒
MAX_CLIP = 15.0
MIN_MATCH = 0.6  # 原句至少有这么多字符能在识别结果里对上
ORPHAN_AGE = 600  # 刚写出、还没存进数据库的片段不要当成没人用

_jobs = ThreadPoolExecutor(max_workers=1)  # 一个个来，同一段的第二个 GAP 能用上缓存


def enabled() -> bool:
    return config.ASR_MODEL != "off" and config.LLM_MODEL != "mock" and bool(config.ASR_API_KEY)


# ---------- 读写原音频 ----------

def _read(path: str) -> tuple[bytes, int]:
    with wave.open(str(config.UPLOAD_DIR / path)) as w:
        return w.readframes(w.getnframes()), w.getframerate()


def _window(chunks: list[str], idx: int, chunk_seconds: int) -> tuple[bytes, int, float]:
    """第 idx 段加上前后各 MARGIN 秒 → (PCM, 采样率, 这段声音在整份资料里的开始秒数)。"""
    pcm, rate = _read(chunks[idx])
    pre = _read(chunks[idx - 1])[0][-MARGIN * rate * 2:] if idx > 0 else b""
    post = _read(chunks[idx + 1])[0][:MARGIN * rate * 2] if idx + 1 < len(chunks) else b""
    return pre + pcm + post, rate, idx * chunk_seconds - len(pre) / 2 / rate


def cut(chunks: list[str], start: float, end: float, chunk_seconds: int) -> str:
    """按整份资料里的秒数截一段（可以跨分段），存成 WAV，返回文件名。"""
    out, rate = bytearray(), 16000
    for i, path in enumerate(chunks):
        c0 = i * chunk_seconds
        if c0 >= end:
            break
        if c0 + chunk_seconds <= start:
            continue
        pcm, rate = _read(path)
        a = max(0, int((start - c0) * rate)) * 2
        b = min(len(pcm), int((end - c0) * rate) * 2)
        out += pcm[a:b]
    return write_wav(bytes(out), rate, f"clip-{uuid.uuid4().hex}.wav")


# ---------- 识别 ----------

def _recognize(pcm: bytes, rate: int) -> list[dict]:
    """实时识别一段 PCM → 逐个词（中文是逐字）[{"t": 文字, "b": 开始秒, "e": 结束秒, "p": 后面的标点}]。"""
    return asyncio.run(asyncio.wait_for(_recognize_ws(pcm, rate), 120))


async def _recognize_ws(pcm: bytes, rate: int) -> list[dict]:
    import websockets

    task_id = uuid.uuid4().hex
    header = {"task_id": task_id, "streaming": "duplex"}
    words: list[dict] = []
    async with websockets.connect(WS_URL, additional_headers={"Authorization": f"bearer {config.ASR_API_KEY}"}) as ws:
        await ws.send(json.dumps({
            "header": {"action": "run-task", **header},
            "payload": {"task_group": "audio", "task": "asr", "function": "recognition", "model": config.ASR_MODEL,
                        "parameters": {"format": "pcm", "sample_rate": rate, "language_hints": ["en", "zh"]},
                        "input": {}},
        }))
        started = asyncio.Event()

        async def receive():
            async for raw in ws:
                ev = json.loads(raw)
                name = ev["header"]["event"]
                if name == "task-started":
                    started.set()
                elif name == "result-generated":
                    s = ev["payload"]["output"].get("sentence") or {}
                    if s.get("sentence_end"):
                        words.extend({"t": w["text"], "b": w["begin_time"] / 1000, "e": w["end_time"] / 1000,
                                      "p": w.get("punctuation") or ""} for w in s.get("words") or [])
                elif name == "task-failed":
                    raise RuntimeError(f"识别失败：{ev['header'].get('error_message')}")
                elif name == "task-finished":
                    return

        receiver = asyncio.create_task(receive())
        done, _ = await asyncio.wait([receiver, asyncio.create_task(started.wait())], return_when=asyncio.FIRST_COMPLETED)
        if receiver in done:
            receiver.result()  # 还没开始就失败了：把错误抛出来
            return words
        step = rate * 2  # 一次发 1 秒，比实时快
        for i in range(0, len(pcm), step):
            await ws.send(pcm[i:i + step])
        await ws.send(json.dumps({"header": {"action": "finish-task", **header}, "payload": {"input": {}}}))
        await receiver
    return words


# ---------- 在识别结果里找原句 ----------

_KEEP = re.compile(r"[0-9a-z一-鿿]")
_SENTENCE_END = re.compile(r"[.?!。？！]")


def _chars(words: list[dict]) -> tuple[str, list[int]]:
    """把识别结果拼成只留字母数字汉字的小写串，并记下每个字符来自第几个词。"""
    text, owner = [], []
    for i, w in enumerate(words):
        for ch in w["t"].lower():
            if _KEEP.match(ch):
                text.append(ch)
                owner.append(i)
    return "".join(text), owner


def _norm(s: str) -> str:
    return "".join(_KEEP.findall((s or "").lower()))


def _match(text: str, owner: list[int], query: str) -> tuple[int, int] | None:
    """query 在识别结果里的位置 → (第一个词, 最后一个词)。允许识别和原文有少量出入。"""
    q = _norm(query)
    if len(q) < 3 or not text:
        return None
    sm = difflib.SequenceMatcher(None, q, text, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size]
    if not blocks:
        return None
    anchor = max(blocks, key=lambda b: b.size)
    reach = len(q) * 1.5  # 离最长一段太远的零散匹配不算
    near = [b for b in blocks if abs(b.b - anchor.b) <= reach and abs((b.b - anchor.b) - (b.a - anchor.a)) <= len(q) * 0.5]
    if sum(b.size for b in near) < len(q) * MIN_MATCH:
        return None
    first = min(b.b for b in near)
    last = max(b.b + b.size for b in near) - 1
    return owner[first], owner[last]


def _sentence(words: list[dict], first: int, last: int) -> tuple[int, int]:
    """把词的范围扩到所在的整句。"""
    ends = lambda i: bool(_SENTENCE_END.search(words[i]["p"] + words[i]["t"][-1:]))  # noqa: E731
    while first > 0 and not ends(first - 1):
        first -= 1
    while last < len(words) - 1 and not ends(last):
        last += 1
    return first, last


def find_span(words: list[dict], quote: str | None, names: list[str]) -> tuple[float, float] | None:
    """原句（或单词、表达本身所在的那句）的起止秒数，已加上前后留白、不超过 MAX_CLIP。"""
    text, owner = _chars(words)
    secs = lambda r: (words[r[0]]["b"], words[r[1]]["e"])  # noqa: E731
    by_quote = _match(text, owner, quote) if quote else None
    by_name = next((r for n in names if (r := _match(text, owner, n))), None)
    room = MAX_CLIP - 2 * PAD
    if by_quote and secs(by_quote)[1] - secs(by_quote)[0] <= room:
        first, last = by_quote
    elif by_name:  # 原句太长（整段都被当成了原句）或没找到：截表达所在的那句
        first, last = _sentence(words, *by_name)
        if words[last]["e"] - words[first]["b"] > room:
            a, b = secs(by_name)
            mid = (a + b) / 2
            return max(0.0, words[first]["b"], mid - room / 2 - PAD), min(words[last]["e"], mid + room / 2) + PAD
    elif by_quote:
        start = secs(by_quote)[0]
        return max(0.0, start - PAD), start + room + PAD
    else:
        return None
    # 前后留白，但不带进相邻的词：最多切到和邻词之间停顿的中点
    start, end = secs((first, last))
    lo = start - PAD if first == 0 else max(start - PAD, min((words[first - 1]["e"] + start) / 2, start - 0.15))
    hi = end + PAD if last == len(words) - 1 else min(end + PAD, max((end + words[last + 1]["b"]) / 2, end + 0.15))
    return max(0.0, lo), hi


# ---------- 后台任务 ----------

def _words_for(db, m: Material, idx: int, chunk_seconds: int) -> list[dict]:
    cache = dict(m.word_times or {})
    if str(idx) not in cache:
        pcm, rate, offset = _window(m.audio_chunks, idx, chunk_seconds)
        cache[str(idx)] = [{**w, "b": round(w["b"] + offset, 2), "e": round(w["e"] + offset, 2)}
                           for w in _recognize(pcm, rate)]
        m.word_times = cache  # 整个换掉，SQLAlchemy 才知道 JSON 改了
        db.commit()
    return cache[str(idx)]


def make_clip(encounter_id: int) -> str | None:
    from .materials import AUDIO_CHUNK_SECONDS, unit_names

    with SessionLocal() as db:
        enc = db.get(Encounter, encounter_id)
        m = enc.material if enc else None
        if enc is None or enc.clip_path or m is None or enc.material_seg is None:
            return None
        if m.kind != "audio" or not m.audio_chunks or enc.material_seg >= len(m.segments or []):
            return None
        t = m.segments[enc.material_seg].get("t")
        if t is None:
            return None
        idx = min(int(t // AUDIO_CHUNK_SECONDS), len(m.audio_chunks) - 1)
        words = _words_for(db, m, idx, AUDIO_CHUNK_SECONDS)
        span = find_span(words, enc.source_text, unit_names(enc.gap.unit))
        if span is None:
            log.info("encounter %s: 原句在识别结果里没找到，不截原声", encounter_id)
            return None
        path = cut(m.audio_chunks, *span, AUDIO_CHUNK_SECONDS)
        try:
            enc.clip_path = path
            db.commit()
        except Exception:  # 截的时候这条遇见被撤销了
            (config.UPLOAD_DIR / path).unlink(missing_ok=True)
            raise
        return path


def _safe(encounter_id: int):
    try:
        make_clip(encounter_id)
    except Exception:  # noqa: BLE001  截不出原声只是少了个片段，复习时退回合成音
        log.exception("encounter %s: 截原声失败", encounter_id)


def start(encounter_ids: list[int]):
    if not enabled():
        return
    for i in encounter_ids:
        _jobs.submit(_safe, i)


def remove_orphans(db) -> int:
    """删掉已经没有遇见在用的原声片段（GAP 被删、记录被撤销之后）。"""
    used = {p for (p,) in db.query(Encounter.clip_path).filter(Encounter.clip_path.isnot(None))}
    now, n = time.time(), 0
    for f in config.UPLOAD_DIR.glob("clip-*.wav"):
        if f.name not in used and now - f.stat().st_mtime > ORPHAN_AGE:
            f.unlink(missing_ok=True)
            n += 1
    return n
