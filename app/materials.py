"""学习资料：用户自己提供的课程文稿、字幕或录音。AI 先“备课”，之后的对话围绕资料进行。

资料统一整理成若干段：[{"t": 开始秒数或 None, "text": 这一段的文字}]。
有时间轴（字幕、音频转写）的段带时间，纯文本按段落分。
"""

import difflib
import io
import re
import subprocess
import urllib.error
import urllib.request
import uuid
import wave
from .tenant import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import config, llm, voice
from .db import SessionLocal
from .models import Material
from .prompts import MATERIAL_PREP_SYSTEM, OCR_SYSTEM, TRANSCRIBE_SYSTEM

MAX_TEXT_CHARS = 100_000  # 资料文字上限（约一小时的讲解）
MAX_AUDIO_MINUTES = 30
MAX_IMAGES = 20  # 一份图片资料最多几张（报纸几版、书的几页）
AUDIO_CHUNK_SECONDS = 60  # 前端把音频切成 1 分钟一段上传，逐段转写
SUBTITLE_MERGE_SECONDS = 20  # 字幕一句一条太碎，合并成约 20 秒一段

_jobs = ThreadPoolExecutor(max_workers=2)  # 转写、备课这类后台任务
_asr = ThreadPoolExecutor(max_workers=4)  # 逐段转写
_words = ThreadPoolExecutor(max_workers=16)  # 贴链接的资料：逐分钟识别（带词级时间），30 分钟约半分钟
MAX_LINK_MINUTES = 90


# ---------- 时间与分段 ----------

def fmt_time(t: float | None) -> str | None:
    if t is None:
        return None
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def segment_label(segments: list[dict], i: int) -> str:
    seg = segments[i] if 0 <= i < len(segments) else {}
    if seg.get("t") is not None:
        return fmt_time(seg["t"])
    if seg.get("img"):
        return f"图 {seg['img']}"
    return f"第 {seg['page']} 页" if seg.get("page") else f"第 {i + 1} 段"


_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?"


def _seconds(h, m, s, ms=None) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + (int(ms) / 10 ** len(ms) if ms else 0)


def parse_subtitles(text: str) -> list[dict]:
    """解析 SRT / VTT 字幕，合并成约 20 秒一段。"""
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = [l.strip() for l in block.strip().splitlines() if l.strip()]
        for i, line in enumerate(lines):
            m = re.match(_TIME + r"\s*-->", line)
            if m:
                words = " ".join(re.sub(r"<[^>]+>", "", l) for l in lines[i + 1 :]).strip()
                if words:
                    cues.append((_seconds(*m.groups()), words))
                break
    segments: list[dict] = []
    for t, words in cues:
        if segments and t - segments[-1]["t"] < SUBTITLE_MERGE_SECONDS:
            segments[-1]["text"] += " " + words
        else:
            segments.append({"t": t, "text": words})
    return segments


def parse_text(text: str) -> list[dict]:
    """纯文本：行首带 [03:25] 或 03:25 的按时间分段；否则按空行分段，长段落再切开。"""
    text = text.replace("\r", "").strip()
    if re.search(r"-->", text):
        subs = parse_subtitles(text)
        if subs:
            return subs
    timed = [re.match(r"^\s*\[?" + _TIME + r"\]?\s+(.+)$", l) for l in text.splitlines() if l.strip()]
    if timed and all(timed):
        return [{"t": _seconds(*m.groups()[:4]), "text": m.group(5).strip()} for m in timed]
    return [{"t": None, "text": t} for t in _chunks(text)]


def _chunks(text: str, size: int = 400) -> list[str]:
    """按空行分段，长段落在换行或句号处切开，每段不超过约 400 字。"""
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"\s*\n\s*", "\n", para.strip())
        while para:
            if len(para) <= size:
                out.append(para)
                break
            cut = max(para.rfind("\n", 0, size), para.rfind("。", 0, size), para.rfind(". ", 0, size))
            cut = cut + 1 if cut > size // 4 else size
            out.append(para[:cut].strip())
            para = para[cut:].strip()
    return out


class DocumentError(ValueError):
    """文档读不出文字（扫描件、加密、格式不对），消息直接给用户看。"""


def parse_pdf(data: bytes) -> list[dict]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError("这个 PDF 设了密码，请先去掉密码再上传")
        pages = [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, ValueError, KeyError) as e:
        if isinstance(e, DocumentError):
            raise
        raise DocumentError("这个 PDF 打不开，可能已损坏") from e
    segments = [{"t": None, "page": n, "text": t} for n, text in enumerate(pages, 1) for t in _chunks(text)]
    if sum(len(re.sub(r"\s", "", s["text"])) for s in segments) < 20 * max(len(pages), 1) // 2:
        raise DocumentError("这个 PDF 读不出文字，可能是扫描件（整页是图片）。可以复制里面的文字粘贴进来")
    return segments


def parse_docx(data: bytes) -> list[dict]:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001  python-docx 对坏文件抛各种异常
        raise DocumentError("这个 Word 文件打不开，确认是 .docx 格式") from e
    paras = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = list(dict.fromkeys(c.text.strip() for c in row.cells if c.text.strip()))
            if cells:
                paras.append(" | ".join(cells))
    # Word 的段落通常很短：几段合成一段，每段约 400 字
    segments, buf = [], ""
    for p in paras:
        if buf and len(buf) + len(p) > 400:
            segments.append(buf)
            buf = ""
        buf = f"{buf}\n{p}" if buf else p
    if buf:
        segments.append(buf)
    texts = [t for s in segments for t in _chunks(s)]
    if not texts:
        raise DocumentError("这个 Word 文件里没有读到文字")
    return [{"t": None, "text": t} for t in texts]


def parse_document(data: bytes, ext: str) -> tuple[list[dict], str]:
    """PDF / Word → (分段, kind)。"""
    if ext == ".pdf":
        return parse_pdf(data), "pdf"
    if ext == ".docx":
        return parse_docx(data), "word"
    raise DocumentError("老的 .doc 格式读不了，请在 Word 里“另存为” .docx 再上传")


def total_chars(segments: list[dict]) -> int:
    return sum(len(s["text"]) for s in segments)


def conversation_materials(db, conv) -> list[Material]:
    """这段对话挂了哪些资料，按附上的先后排列（重新附上的算最新）。旧版对话的资料算一开头就附上。"""
    ids: list[int] = [conv.material_id] if conv.material_id else []
    for m in conv.messages:
        if m.role == "material" and m.material_id:
            if m.material_id in ids:
                ids.remove(m.material_id)
            ids.append(m.material_id)
    return [mat for mid in ids if (mat := db.get(Material, mid)) is not None]


def full_text(material: Material) -> str:
    """给模型看的原文：每段前面标上时间或段号。"""
    return "\n".join(f"[{segment_label(material.segments, i)}] {s['text']}" for i, s in enumerate(material.segments or []))


def notes_text(material: Material) -> str:
    n = material.notes or {}
    lines = []
    if n.get("summary"):
        lines.append(f"概要：{n['summary']}")
    for s in n.get("sections") or []:
        lines.append(f"- [{s.get('pos', '')}] {s.get('title', '')}")
    for e in n.get("expressions") or []:
        lines.append(f"- {e.get('text', '')}：{e.get('meaning', '')}（原句：{e.get('quote', '')}，{e.get('pos', '')}）")
    return "\n".join(lines)


# ---------- 定位：遭遇里的原句在资料哪一段 ----------

def _norm(s: str) -> str:
    return re.sub(r"[\s\"“”'‘’.,!?;:，。！？；：…]+", " ", s.lower()).strip()


def unit_names(unit) -> list[str]:
    """单词/表达在原文里可能的写法，如 “gonna (going to)”、“go Dutch / split the bill”。"""
    names = [unit.display, re.sub(r"[（(].*?[)）]", "", unit.display), unit.key.partition("#")[0],
             *re.split(r"\s*/\s*", unit.display)]
    return [n for n in dict.fromkeys(n.strip() for n in names) if len(n) >= 3]


def locate(material: Material, quote: str | None) -> int | None:
    if not quote or not material.segments:
        return None
    q = _norm(quote)
    if not q:
        return None
    best, best_score = None, 0.0
    for i, seg in enumerate(material.segments):
        text = _norm(seg["text"])
        if q in text:
            return i
        match = difflib.SequenceMatcher(None, q, text, autojunk=False).find_longest_match(0, len(q), 0, len(text))
        score = match.size / len(q)
        if score > best_score:
            best, best_score = i, score
    return best if best_score >= 0.6 else None


# ---------- 后台任务：转写 → 备课 ----------

def _update(material_id: int, **fields):
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        if m is None:
            return None
        for k, v in fields.items():
            setattr(m, k, v)
        m.updated_at = datetime.now()
        s.commit()
        return m


def _safe(job, material_id: int):
    try:
        job(material_id)
    except Exception as e:  # noqa: BLE001  后台任务出任何错都要让用户看到，而不是一直卡在“处理中”
        _update(material_id, status="failed", error=f"处理失败：{e}")


def start_prepare(material_id: int):
    _jobs.submit(_safe, _prepare, material_id)


def start_transcribe(material_id: int):
    _jobs.submit(_safe, _transcribe, material_id)


def _transcribe_chunk(path: str) -> str:
    return llm.complete([
        {"role": "system", "content": TRANSCRIBE_SYSTEM},
        {"role": "user", "content": [llm.audio_part(config.UPLOAD_DIR / path)]},
    ], config.VOICE_MODEL).strip()


def _transcribe(material_id: int):
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        chunks = list(m.audio_chunks or []) if m else []
    if not chunks:
        return
    _update(material_id, status="transcribing", progress={"done": 0, "total": len(chunks)}, error=None)
    futures = [_asr.submit(_transcribe_chunk, c) for c in chunks]
    segments = []
    try:
        for i, f in enumerate(futures):
            text = f.result()
            if not voice.is_no_speech(text):  # 这一分钟没人说话（片头音乐、空白）就跳过
                segments.append({"t": i * AUDIO_CHUNK_SECONDS, "text": text})
            _update(material_id, progress={"done": i + 1, "total": len(chunks)})
    except llm.LLMError as e:
        _update(material_id, status="failed", error=f"转写失败：{e}")
        return
    if not segments:
        _update(material_id, status="failed", error="没有听出内容，确认一下文件里有声音")
        return
    _update(material_id, segments=segments)
    _prepare(material_id)


def start_link(material_id: int):
    _jobs.submit(_safe, _from_link, material_id)


BV_ID = re.compile(r"(BV[0-9A-Za-z]{10})")
BILI_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # 不跟过去：服务器打开 B 站网页会被拦（412），只要跳转目标的地址


def _expand(url: str) -> str:
    """B 站 App 分享出来的是 b23.tv 短链接：只读出它跳到哪个视频地址。"""
    if "b23.tv/" not in url:
        return url
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": BILI_UA})
    try:
        with opener.open(req, timeout=15) as r:
            return r.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            return e.headers["Location"]
        raise




_bili_cookie: str | None = None


def _bili_guest_cookie(fresh: bool = False) -> str:
    """B 站接口（2026-11 起）不带访客 cookie（buvid3/buvid4）会 412：先向它领一个，不用登录。"""
    global _bili_cookie
    if _bili_cookie is None or fresh:
        import json
        req = urllib.request.Request("https://api.bilibili.com/x/frontend/finger/spi",
                                     headers={"User-Agent": BILI_UA, "Referer": "https://www.bilibili.com/"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r).get("data") or {}
        _bili_cookie = f"buvid3={d.get('b_3', '')}; buvid4={d.get('b_4', '')}"
    return _bili_cookie


def _bili_get(url: str, raw: bool = False):
    import json
    for attempt in range(2):
        req = urllib.request.Request(url, headers={"User-Agent": BILI_UA, "Referer": "https://www.bilibili.com/",
                                                   "Origin": "https://www.bilibili.com",
                                                   "Cookie": _bili_guest_cookie(fresh=attempt > 0)})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read() if raw else json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 412 or attempt:  # 412：cookie 可能过期了，换一个再试一次
                raise


def _download_bilibili(bvid: str, page: int) -> tuple[str, dict]:
    """B 站：服务器（机房 IP）打开视频网页会被拦（412），但公开接口能用：查视频信息 → 取音频流 → 下载。"""
    view = _bili_get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}")
    if view.get("code") != 0:
        raise ValueError(view.get("message") or "视频打不开")
    d = view["data"]
    pages = d.get("pages") or [{"cid": d["cid"], "duration": d["duration"], "part": ""}]
    part = pages[min(max(page, 1), len(pages)) - 1]
    if (part.get("duration") or 0) > MAX_LINK_MINUTES * 60:
        raise ValueError(f"视频超过 {MAX_LINK_MINUTES} 分钟，先选其中一段")
    play = _bili_get(f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={part['cid']}&fnval=16")
    audios = ((play.get("data") or {}).get("dash") or {}).get("audio") or []
    if not audios:
        raise ValueError(play.get("message") or "没拿到音频（可能需要登录或是付费视频）")
    best = max(audios, key=lambda a: a.get("bandwidth") or 0)
    name = f"mat-{uuid.uuid4().hex}.m4a"
    (config.UPLOAD_DIR / name).write_bytes(_bili_get(best.get("baseUrl") or best["base_url"], raw=True))
    title = d["title"] + (f" · {part['part']}" if len(pages) > 1 and part.get("part") else "")
    url = f"https://www.bilibili.com/video/{bvid}" + (f"?p={page}" if page > 1 else "")
    return name, {"title": title, "uploader": (d.get("owner") or {}).get("name") or "", "duration": part.get("duration"),
                  "webpage_url": url}


def _download(url: str) -> tuple[str, dict]:
    """下载视频的音频（不要画面）→ (UPLOAD_DIR 里的文件名, 视频信息)。B 站走公开接口，其他网站用 yt-dlp。"""
    url = _expand(url)
    if "bilibili.com" in url and (bv := BV_ID.search(url)):
        page = re.search(r"[?&]p=(\d+)", url)
        return _download_bilibili(bv.group(1), int(page.group(1)) if page else 1)
    import yt_dlp
    stem = f"mat-{uuid.uuid4().hex}"
    opts = {"format": "bestaudio[ext=m4a]/bestaudio", "outtmpl": str(config.UPLOAD_DIR / f"{stem}.%(ext)s"),
            "noplaylist": True, "quiet": True, "no_warnings": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if (info.get("duration") or 0) > MAX_LINK_MINUTES * 60:
            raise ValueError(f"视频超过 {MAX_LINK_MINUTES} 分钟，先选其中一段")
        info = ydl.extract_info(url, download=True)
        return Path(ydl.prepare_filename(info)).name, info


def _pcm16k(path: str) -> bytes:
    """任意音频 → 16kHz 单声道 16 位 PCM。"""
    out = subprocess.run([config.FFMPEG, "-v", "error", "-i", str(config.UPLOAD_DIR / path), "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True)
    return out.stdout


SENT_END = re.compile(r"[.?!。？！]")
MAX_SENTENCE_SECONDS = 25  # 一句太长（老师一口气讲很久）就在逗号处断开，进度条上好找


def listen_sentences(words: list[dict]) -> list[dict]:
    """识别出的词（带时间、标点）→ 句子：[{"i", "s", "e", "text", "w": [[开始, 结束, 词]]}]。"""
    out, cur = [], []

    def flush():
        if cur:
            text = re.sub(r"\s+", " ", "".join(w["t"] + w["p"] for w in cur)).strip()
            if text:
                out.append({"i": len(out) + 1, "s": round(cur[0]["b"], 2), "e": round(cur[-1]["e"], 2), "text": text,
                            "w": [[round(w["b"], 2), round(w["e"], 2), (w["t"] + w["p"]).strip()] for w in cur if w["t"].strip()]})
        cur.clear()

    for w in words:
        cur.append(w)
        long = cur[-1]["e"] - cur[0]["b"] > MAX_SENTENCE_SECONDS
        if SENT_END.search(w["p"] or "") or (long and w["p"]):
            flush()
    flush()
    return out


def _from_link(material_id: int):
    """贴视频链接：下载音频 → 切成 1 分钟一段 → 并行识别（带词级时间）→ 按句切 → 备课。"""
    from . import clips
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        url = m.link if m else ""
    if not url:
        return
    _update(material_id, status="transcribing", progress={"done": 0, "total": 0, "stage": "下载"}, error=None)
    try:
        audio, info = _download(url)
    except Exception as e:  # noqa: BLE001  链接打不开、要登录、太长……都告诉用户
        _update(material_id, status="failed", error=f"下载失败：{str(e)[:300]}")
        return
    rate = 16000
    pcm = _pcm16k(audio)
    step = AUDIO_CHUNK_SECONDS * rate * 2
    parts = [pcm[i:i + step] for i in range(0, len(pcm), step)]
    chunks = [voice.write_wav(p, rate, f"mat-{uuid.uuid4().hex}.wav") for p in parts]
    title = (info.get("title") or "").strip()[:200]
    fields = {"audio_chunks": chunks, "source_note": info.get("uploader") or "", "link": info.get("webpage_url") or url}
    if title:
        fields["title"] = title
    _update(material_id, progress={"done": 0, "total": len(parts), "stage": "识别"}, **fields)

    done = 0
    results: list[list[dict]] = [[] for _ in parts]

    def run(k):
        return k, clips._recognize(parts[k], rate)

    for k, ws in _words.map(run, range(len(parts))):
        results[k] = ws
        done += 1
        _update(material_id, progress={"done": done, "total": len(parts), "stage": "识别"})
    words = [{"t": w["t"], "p": w.get("p") or "", "b": w["b"] + k * AUDIO_CHUNK_SECONDS, "e": w["e"] + k * AUDIO_CHUNK_SECONDS}
             for k, ws in enumerate(results) for w in ws]
    sentences = listen_sentences(words)
    if not sentences:
        _update(material_id, status="failed", error="没有听出内容，确认一下视频里有人说话")
        return
    segments, cur = [], []  # 给备课、资料页用：约 30 秒一段
    for s_ in sentences:
        if cur and s_["s"] - cur[0]["s"] > 30:
            segments.append({"t": cur[0]["s"], "text": " ".join(x["text"] for x in cur)})
            cur = []
        cur.append(s_)
    if cur:
        segments.append({"t": cur[0]["s"], "text": " ".join(x["text"] for x in cur)})
    _update(material_id, segments=segments, listen={"audio": audio, "duration": round(len(pcm) / 2 / rate, 2),
                                                    "sentences": sentences})
    _prepare(material_id)


def start_ocr(material_id: int):
    _jobs.submit(_safe, _ocr, material_id)


def _ocr_one(path: str) -> str:
    return llm.complete([
        {"role": "system", "content": OCR_SYSTEM},
        {"role": "user", "content": [llm.image_part(config.UPLOAD_DIR / path)]},
    ]).strip()


def _ocr(material_id: int):
    """图片资料：逐张抄下文字（几张同时进行），按图分段后备课。"""
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        images = list(m.images or []) if m else []
    if not images:
        return
    _update(material_id, status="transcribing", progress={"done": 0, "total": len(images)}, error=None)
    futures = [_asr.submit(_ocr_one, p) for p in images]
    segments = []
    try:
        for n, f in enumerate(futures, 1):
            text = f.result()
            if text and text != "[无文字]":
                segments += [{"t": None, "img": n, "text": t} for t in _chunks(text)]
            _update(material_id, progress={"done": n, "total": len(images)})
    except llm.LLMError as e:
        _update(material_id, status="failed", error=f"识别图片失败：{e}")
        return
    if not segments:
        _update(material_id, status="failed", error="图片里没有认出文字，换一张清楚些的试试")
        return
    if total_chars(segments) > MAX_TEXT_CHARS:
        _update(material_id, status="failed", error="图片里的文字太多了，请分成几份资料")
        return
    _update(material_id, segments=segments)
    _prepare(material_id)


def _prepare(material_id: int):
    """备课：通读全文，整理出分段概要和博主讲到的表达。"""
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        if m is None:
            return
        title, source, text = m.title, m.source_note, full_text(m)
    _update(material_id, status="preparing", error=None)
    try:
        raw = llm.complete([
            {"role": "system", "content": MATERIAL_PREP_SYSTEM},
            {"role": "user", "content": f"资料标题：{title}\n来源：{source or '未填写'}\n\n全文：\n{text}"},
        ])
        data = llm.parse_json(raw)
    except llm.LLMError as e:
        _update(material_id, status="failed", error=f"备课失败：{e}")
        return
    notes = {
        "summary": str(data.get("summary") or "").strip(),
        "sections": [{"pos": str(x.get("pos") or "").strip("[]【】 "), "title": str(x.get("title") or "")}
                     for x in data.get("sections") or [] if isinstance(x, dict)][:40],
        "expressions": [{k: str(x.get(k) or "").strip("[]【】 ") if k == "pos" else str(x.get(k) or "") for k in ("text", "meaning", "quote", "pos")}
                        for x in data.get("expressions") or [] if isinstance(x, dict) and x.get("text")][:60],
    }
    _update(material_id, notes=notes, status="ready", progress=None)
