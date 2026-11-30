"""资料页上传的文件：分片收下 → 转成文字（带页码或时间）→ 超过 5 万 token 按顺序切成几份。

支持 PDF、Word（.docx）、纯文本 / Markdown / 字幕、音频、视频。
- PDF 有文字的页直接抽文字；扫描页（整页是图）用 PyMuPDF 渲染成图片，交给文字模型抄写。
- 音频、视频在服务器上用 ffmpeg 抽出声音，1 分钟一段并行识别（带逐词时间，和精听同一条路），
  另存一份压缩音频供播放，原文件处理完立刻删掉（视频不留在服务器上）。
- 不做摘要、不识别章节：整份全文交给模型；太长就在段落、换页或句子之间切开，告诉用户分成了几份。
"""
from __future__ import annotations

import base64
import json
import logging
import re
import subprocess
import threading
import uuid
from pathlib import Path

from . import config, llm, materials
from .db import SessionLocal
from .models import Material
from .prompts import OCR_SYSTEM

log = logging.getLogger(__name__)

PART_TOKENS = 50_000  # 每份上限：通话模型带一份约 5 万 token，第一句约 5 秒，之后约 1 秒（2026-11-29 实测）
MAX_MEDIA_SECONDS = 3 * 3600
SLICE_BYTES = 8 * 1024 * 1024  # 浏览器每次传 8MB，远低于 nginx 的单次上限

DOC_EXT = {".pdf": "pdf", ".docx": "word", ".doc": "word"}
TEXT_EXT = {".txt": "text", ".md": "text", ".srt": "subtitle", ".vtt": "subtitle"}
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".oga", ".opus", ".flac", ".amr", ".wma"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp", ".flv"}
MAX_BYTES = {"pdf": 200 << 20, "word": 50 << 20, "text": 10 << 20, "subtitle": 10 << 20, "audio": 1 << 30, "video": 4 << 30}


def kind_of(filename: str) -> str | None:
    ext = Path(filename).suffix.lower()
    if ext in DOC_EXT:
        return DOC_EXT[ext]
    if ext in TEXT_EXT:
        return TEXT_EXT[ext]
    if ext in AUDIO_EXT:
        return "audio"
    if ext in VIDEO_EXT:
        return "video"
    return None


# ---------- 长度 ----------

_CJK = re.compile(r"[　-〿㐀-鿿豈-﫿＀-￯]")


def est_tokens(text: str) -> int:
    """估算 token：实测中文约 0.9 token/字，英文约 4 个字符 1 token。"""
    cjk = len(_CJK.findall(text))
    return int(cjk * 0.9 + (len(text) - cjk) / 4) + 1


# ---------- 分片上传 ----------

def _incoming() -> Path:
    d = config.UPLOAD_DIR / "incoming"
    d.mkdir(parents=True, exist_ok=True)
    return d


def start_upload(filename: str, size: int) -> dict:
    kind = kind_of(filename)
    if kind is None:
        raise ValueError("这种文件还不支持。可以传 PDF、Word（.docx）、txt、字幕、音频或视频")
    if kind == "word" and filename.lower().endswith(".doc"):
        raise ValueError("老的 .doc 格式读不了，请在 Word 里“另存为” .docx 再上传")
    if size <= 0:
        raise ValueError("文件是空的")
    if size > MAX_BYTES[kind]:
        raise ValueError(f"文件太大了（超过 {MAX_BYTES[kind] >> 20}MB）")
    uid = uuid.uuid4().hex
    (_incoming() / f"{uid}.json").write_text(json.dumps({"filename": filename[:255], "size": size, "kind": kind}, ensure_ascii=False))
    (_incoming() / f"{uid}.part").write_bytes(b"")
    return {"upload_id": uid, "slice": SLICE_BYTES}


def _upload_paths(uid: str) -> tuple[Path, Path]:
    if not re.fullmatch(r"[a-f0-9]{32}", uid):
        raise ValueError("上传编号不对")
    meta, part = _incoming() / f"{uid}.json", _incoming() / f"{uid}.part"
    if not meta.exists() or not part.exists():
        raise ValueError("这次上传已失效，请重新选择文件")
    return meta, part


def append_slice(uid: str, offset: int, data: bytes) -> int:
    """按偏移追加；同一片重复发来（网络重试）直接忽略。返回已收到的字节数。"""
    meta, part = _upload_paths(uid)
    info = json.loads(meta.read_text())
    have = part.stat().st_size
    if offset < have:
        return have
    if offset > have:
        raise ValueError("上传中断了，请重新选择文件")
    if len(data) > SLICE_BYTES or have + len(data) > info["size"]:
        raise ValueError("上传的数据不对")
    with part.open("ab") as f:
        f.write(data)
    return have + len(data)


def finish_upload(uid: str) -> tuple[dict, Path]:
    meta, part = _upload_paths(uid)
    info = json.loads(meta.read_text())
    if part.stat().st_size != info["size"]:
        raise ValueError("文件还没传完")
    final = part.with_suffix(Path(info["filename"]).suffix.lower() or ".bin")
    part.rename(final)
    meta.unlink(missing_ok=True)
    return info, final


def cancel_upload(uid: str):
    """上传途中取消：收到的半截文件直接删掉。"""
    if not re.fullmatch(r"[a-f0-9]{32}", uid):
        raise ValueError("上传编号不对")
    for suffix in (".json", ".part"):
        (_incoming() / f"{uid}{suffix}").unlink(missing_ok=True)


def drop_stale_uploads(max_age_hours: int = 24):
    import time
    cutoff = time.time() - max_age_hours * 3600
    for p in _incoming().glob("*"):
        if p.stat().st_mtime < cutoff:
            p.unlink(missing_ok=True)


# ---------- 处理 ----------

def start(material_id: int, path: Path):
    materials._jobs.submit(_run, material_id, path)


class _Cancelled(Exception):
    """处理中途用户删了这份资料：后面的识别、转写都不再做（不再花钱）。"""


def _check(material_id: int):
    with SessionLocal() as s:
        if s.get(Material, material_id) is None:
            raise _Cancelled()


def _run(material_id: int, path: Path):
    try:
        _process(material_id, path)
    except _Cancelled:
        log.info("material_process_cancelled id=%s", material_id)
    except Exception as e:  # noqa: BLE001  任何错都让用户看到，而不是一直“处理中”
        log.exception("material_process_failed id=%s", material_id)
        msg = str(e) if isinstance(e, (materials.DocumentError, ValueError)) else f"处理失败：{type(e).__name__}"
        materials._update(material_id, status="failed", error=msg[:300], progress=None)
    finally:
        path.unlink(missing_ok=True)  # 原文件（尤其是视频）不留在服务器上


def _progress(material_id: int, stage: str, done: int = 0, total: int = 0):
    materials._update(material_id, progress={"stage": stage, "done": done, "total": total})


def _process(material_id: int, path: Path):
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        if m is None:
            return
        kind = m.kind
    if kind == "pdf":
        segments = _pdf(material_id, path)
        _finish_text(material_id, segments)
    elif kind == "word":
        _progress(material_id, "读取文字")
        _finish_text(material_id, materials.parse_docx(path.read_bytes()))
    elif kind in ("text", "subtitle"):
        _progress(material_id, "读取文字")
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            from charset_normalizer import from_bytes
            best = from_bytes(data).best()
            text = str(best) if best else data.decode("gb18030", errors="replace")
        segments = materials.parse_text(text)
        if not segments:
            raise ValueError("文件里没有读到文字")
        _finish_text(material_id, segments)
    else:
        _media(material_id, path)


# PDF：有文字的页直接用；几乎没字的页当扫描页，渲染成图片交给文字模型抄
def _pdf(material_id: int, path: Path) -> list[dict]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    _progress(material_id, "读取文字")
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise materials.DocumentError("这个 PDF 设了密码，请先去掉密码再上传")
        pages = [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, ValueError, KeyError) as e:
        if isinstance(e, materials.DocumentError):
            raise
        raise materials.DocumentError("这个 PDF 打不开，可能已损坏") from e
    scanned = [i for i, t in enumerate(pages) if len(re.sub(r"\s", "", t)) < 20]
    if scanned:
        try:
            import pymupdf
        except ImportError as e:
            raise materials.DocumentError("这个 PDF 有扫描页（整页是图片），暂时读不了") from e
        doc = pymupdf.open(str(path))
        total = len(scanned)
        _progress(material_id, "识别扫描页", 0, total)
        render = threading.Lock()  # PyMuPDF 同一份文档不能多线程同时渲染：渲染排队，抄写并行

        def ocr(i):
            _check(material_id)
            with render:
                png = doc[i].get_pixmap(dpi=150).tobytes("png")
            image = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}
            text = llm.complete([{"role": "system", "content": OCR_SYSTEM}, {"role": "user", "content": [image]}]).strip()
            return i, "" if text == "[无文字]" else text

        done = 0
        for i, text in materials._asr.map(ocr, scanned):
            pages[i] = text
            done += 1
            _progress(material_id, "识别扫描页", done, total)
    segments = [{"t": None, "page": n, "text": t} for n, text in enumerate(pages, 1) for t in materials._chunks(text)]
    if not segments:
        raise materials.DocumentError("这个 PDF 里没有读到文字")
    return segments


def _finish_text(material_id: int, segments: list[dict]):
    if not segments:
        raise ValueError("文件里没有读到文字")
    parts = _pack(segments, lambda s: est_tokens(s["text"]))
    _save_parts(material_id, [(p, None) for p in parts], _doc_label)


def _pack(items: list, cost) -> list[list]:
    """按顺序装，每份不超过 PART_TOKENS；有页码时尽量在换页处切。"""
    total = sum(cost(x) for x in items)
    if total <= PART_TOKENS:
        return [items]
    n = -(-total // PART_TOKENS)
    target = total / n  # 平均分，最后一份不会只剩一点点
    parts, cur, used = [], [], 0
    for x in items:
        c = cost(x)
        if cur and (used + c > PART_TOKENS or used >= target):
            cut = len(cur)
            # 往回找最近的换页处（不超过这一份的后 20%），在那里切
            if isinstance(x, dict) and x.get("page") is not None and x["page"] == cur[-1].get("page"):
                for k in range(len(cur) - 1, int(len(cur) * 0.8), -1):
                    if cur[k].get("page") != cur[k - 1].get("page"):
                        cut = k
                        break
            parts.append(cur[:cut])
            cur, used = cur[cut:], sum(cost(y) for y in cur[cut:])
        cur.append(x)
        used += c
    if cur:
        parts.append(cur)
    return parts


def _doc_label(segs: list[dict], listen) -> str:
    pages = [s["page"] for s in segs if s.get("page") is not None]
    if pages:
        return f"第 {pages[0]} 页" if pages[0] == pages[-1] else f"第 {pages[0]}–{pages[-1]} 页"
    return ""


def _start_label(segs: list[dict], listen) -> str:
    """文本、Word 切成的几份没有页码：写这一份从哪句开始。"""
    head = re.sub(r"\s+", " ", segs[0]["text"]).strip() if segs else ""
    return f"从「{head[:18]}{'…' if len(head) > 18 else ''}」开始" if head else ""


def fmt_clock(sec: float) -> str:
    sec = int(sec)
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _media_label(segs, listen) -> str:
    return f"{fmt_clock(listen['offset'])}–{fmt_clock(listen['offset'] + listen['duration'])}"


def _save_parts(material_id: int, parts: list[tuple[list[dict], dict | None]], label):
    """第一份写回原来这条资料，其余每份新建一条，共用 group_key；标题加（1/3）这样的编号。"""
    with SessionLocal() as s:
        m = s.get(Material, material_id)
        if m is None:
            return
        n = len(parts)
        base = m.title
        group = uuid.uuid4().hex if n > 1 else None
        rows = [m]
        for _ in range(n - 1):
            extra = Material(title=base, kind=m.kind, filename=m.filename, source_note=m.source_note, link=m.link,
                             segments=[], status="ready", created_at=m.created_at)
            s.add(extra)
            rows.append(extra)
        for i, (row, (segs, listen)) in enumerate(zip(rows, parts), 1):
            row.segments = segs
            row.listen = listen
            row.tokens = sum(est_tokens(x["text"]) for x in segs)
            row.group_key, row.part_no, row.part_total = group, (i if n > 1 else None), (n if n > 1 else None)
            row.part_label = (label(segs, listen) or (_start_label(segs, listen) if n > 1 else "")) if (n > 1 or listen) else _doc_label(segs, listen)
            row.title = f"{base}（{i}/{n}）" if n > 1 else base
            row.status, row.progress, row.error = "ready", None, None
        s.commit()


# 音频、视频：ffmpeg 抽成 16kHz 单声道 PCM（写到磁盘，不全读进内存）→ 1 分钟一段并行识别 → 按句切
def _media(material_id: int, path: Path):
    from . import clips

    _progress(material_id, "抽取声音")
    pcm_path = path.with_suffix(".pcm")
    listen_path = config.UPLOAD_DIR / f"mat-{uuid.uuid4().hex}.m4a"
    try:
        r = subprocess.run([config.FFMPEG, "-v", "error", "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000",
                            "-f", "s16le", str(pcm_path)], capture_output=True)
        if r.returncode != 0 or not pcm_path.exists() or pcm_path.stat().st_size < 32000:
            raise ValueError("这个文件里没有读出声音")
        seconds = pcm_path.stat().st_size / 32000
        if seconds > MAX_MEDIA_SECONDS:
            raise ValueError(f"太长了（{fmt_clock(seconds)}），请剪到 3 小时以内")
        # 留一份压缩音频给播放器（约 48kbps，每小时约 20MB）；原文件处理完就删
        r = subprocess.run([config.FFMPEG, "-v", "error", "-y", "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", str(pcm_path),
                            "-c:a", "aac", "-b:a", "48k", str(listen_path)], capture_output=True)
        if r.returncode != 0:
            raise ValueError("声音转换失败")
        path.unlink(missing_ok=True)

        rate, step = 16000, 60 * 16000 * 2
        n = -(-pcm_path.stat().st_size // step)
        _progress(material_id, "转写", 0, n)

        def run(k):
            _check(material_id)
            with pcm_path.open("rb") as f:
                f.seek(k * step)
                return k, clips._recognize(f.read(step), rate)

        results: list[list[dict]] = [[] for _ in range(n)]
        done = 0
        for k, ws in materials._words.map(run, range(n)):
            results[k] = ws
            done += 1
            _progress(material_id, "转写", done, n)
    except BaseException:
        listen_path.unlink(missing_ok=True)
        raise
    finally:
        pcm_path.unlink(missing_ok=True)
    words = [{"t": w["t"], "p": w.get("p") or "", "b": w["b"] + k * 60, "e": w["e"] + k * 60}
             for k, ws in enumerate(results) for w in ws]
    sentences = materials.listen_sentences(words)
    if not sentences:
        listen_path.unlink(missing_ok=True)
        raise ValueError("没有听出内容，确认一下文件里有人说话")
    groups = _pack(sentences, lambda x: est_tokens(x["text"]))
    parts = []
    for i, sents in enumerate(groups):
        start = 0.0 if i == 0 else sents[0]["s"]
        end = seconds if i == len(groups) - 1 else groups[i + 1][0]["s"]
        if len(groups) == 1:
            audio = listen_path.name
        else:
            audio = f"mat-{uuid.uuid4().hex}.m4a"
            subprocess.run([config.FFMPEG, "-v", "error", "-y", "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", str(listen_path),
                            "-c", "copy", str(config.UPLOAD_DIR / audio)], capture_output=True, check=True)
        rebased = [{**x, "i": j + 1, "s": round(x["s"] - start, 2), "e": round(x["e"] - start, 2),
                    "w": [[round(b - start, 2), round(e - start, 2), t] for b, e, t in x["w"]]} for j, x in enumerate(sents)]
        parts.append((_media_segments(rebased), {"audio": audio, "duration": round(end - start, 2), "offset": round(start, 2),
                                                  "sentences": rebased}))
    if len(groups) > 1:
        listen_path.unlink(missing_ok=True)
    _save_parts(material_id, parts, _media_label)


def _media_segments(sentences: list[dict]) -> list[dict]:
    """给模型和资料页看的原文：约 30 秒一段，带开始时间。"""
    out, cur = [], []
    for x in sentences:
        if cur and x["s"] - cur[0]["s"] > 30:
            out.append({"t": cur[0]["s"], "text": " ".join(y["text"] for y in cur)})
            cur = []
        cur.append(x)
    if cur:
        out.append({"t": cur[0]["s"], "text": " ".join(y["text"] for y in cur)})
    return out
