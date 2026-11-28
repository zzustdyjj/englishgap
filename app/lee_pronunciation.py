"""Daily lessons from the author's uploads. The mobile reader only sees published boards."""
from datetime import datetime, timedelta, timezone
import base64
from html.parser import HTMLParser

import httpx
import json
import logging
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit


from . import config, materials, pronunciation_timing as timing
from .daily_pronunciation import folder, write_json

AUTHOR = 131058159
LABEL = "英语老师Lee"
MODEL = "gemini-4-hydrogen"
PROMPT = Path(__file__).with_name("pronunciation") / "board_prompt.txt"
BOARD_SOURCE = "lee-v3-transcript"
SKELETON = "lee-skeleton-v2.json"
TRANSCRIPT = "lee-transcript-v1.json"  # 整期阿里云转写：英文逐词、中文逐字，带起止秒
FRAMES = "lee-frames-v1.json"  # 每个讲解段选出的板书帧
BOARD_MIN_HEIGHT = 720
BOARD_PREFERRED_HEIGHT = 1080
BEIJING = timezone(timedelta(hours=8))
WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
log = logging.getLogger(__name__)
BILI_AUTH_PATHS = {"/x/series/recArchivesByKeywords", "/x/web-interface/view", "/x/player/playurl"}


class CatalogUnavailable(ValueError):
    pass


class LessonNeedsReview(ValueError):
    pass


def root():
    return config.STORAGE_ROOT / "pronunciation-daily" / "lee-feed-v1"  # 共用的课程，不分账号


def read(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def assignments(through=None):
    return {p.stem: read(p) for p in sorted((root() / "days").glob("????-??-??.json"))
            if through is None or p.stem <= through}


def select_video(used):
    uploads = ("https://api.bilibili.com/x/series/recArchivesByKeywords"
               f"?mid={AUTHOR}&keywords=&orderby=pubdate&ps=30&pn=")

    def creator_page(url):
        data = authenticated_bili_data(url)
        if data and isinstance(data.get("archives"), list):
            log.info("Pronunciation creator catalog loaded with the Bilibili session")
            return data
        return materials._bili_get(url).get("data") or {}

    try:
        return select_from_catalog(used, uploads, creator_page)
    except (OSError, CatalogUnavailable):
        log.info("Bilibili uploads unavailable; using the author's public listening collection")

    space = "https://api.bilibili.com/x/polymer/web-space"
    listing = materials._bili_get(f"{space}/seasons_series_list?mid={AUTHOR}&page_num=1&page_size=20")
    seasons = (listing.get("data") or {}).get("items_lists", {}).get("seasons_list", [])
    listening = [season["meta"] for season in seasons if "听力合集" in season.get("meta", {}).get("title", "")]
    if not listening:
        raise ValueError("No public listening collection available")
    newest = max(listening, key=lambda season: season.get("ptime") or 0)
    archives = (f"{space}/seasons_archives_list?mid={AUTHOR}&season_id={newest['season_id']}"
                "&page_size=30&sort_reverse=true&page_num=")
    return select_from_catalog(used, archives, lambda url: materials._bili_get(url).get("data") or {})


def select_from_catalog(used, page_url, get_page):
    episodes = []
    page = 1
    while True:
        items = get_page(f"{page_url}{page}").get("archives")
        if not isinstance(items, list):
            raise CatalogUnavailable("Bilibili returned no catalog data")
        if not items:
            raise ValueError("No unused upload")
        batch = [{"bvid": row["bvid"], "title": row["title"], "cover": row.get("pic", ""),
                  "seconds": row.get("duration", 0), "published": row["pubdate"]} for row in items]
        episodes.extend(batch)
        selected = next((v for v in sorted(batch, key=lambda v: -v["published"]) if v["bvid"] not in used), None)
        if selected:
            write_json(root() / "catalog.json", episodes)
            return selected
        if len(items) < 30 or (page > 1 and batch[0]["bvid"] in {v["bvid"] for v in episodes[:-len(batch)]}):
            raise ValueError("No unused upload")
        page += 1


class BoardRuns(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.runs = []

    def newline(self):
        if self.runs and not self.runs[-1].get("break"):
            self.runs.append({"break": True})

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "div", "br"):
            self.newline()
        if tag == "br":
            return
        style = dict(attrs).get("style", "").lower().replace(" ", "")
        marks = []
        if tag == "small" or re.search(r"font-size:(?:0?\.\d+em|[1-9]\d?%|smaller)", style):
            marks.append("small")
        if tag in ("del", "s", "strike") or "line-through" in style:
            marks.append("s")
        if tag == "u" or "underline" in style or "border-bottom:" in style:
            marks.append("u")
        self.stack.append((tag, marks))

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag in ("p", "div"):
            self.newline()

    def handle_data(self, data):
        if not data.strip() and ("\n" in data or not self.runs or self.runs[-1].get("break")):
            return
        text = re.sub(r"\s+", " ", data)
        marks = list(dict.fromkeys(m for _, group in self.stack for m in group))
        self.runs.append({"text": text, "marks": marks} if marks else {"text": text})


def recognize(frame):
    key_file = Path(os.environ.get("PRONUNCIATION_GEMINI_KEY_FILE",
                                   "/opt/englishgap/secrets/pronunciation-gemini-key"))
    payload = {"contents": [{"parts": [{"text": PROMPT.read_text(encoding="utf-8-sig").strip()},
               {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(frame).decode()}}]}],
               "generationConfig": {"temperature": 0, "maxOutputTokens": 8192,
                                    "thinkingConfig": {"thinkingLevel": "LOW"},
                                    "responseMimeType": "application/json"}}
    resp = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
                      headers={"x-goog-api-key": key_file.read_text(encoding="utf-8-sig").strip()},
                      json=payload, proxy=config.GOOGLE_TTS_PROXY or None, timeout=150)
    resp.raise_for_status()
    candidate = resp.json()["candidates"][0]
    if candidate["finishReason"] != "STOP":
        raise ValueError("Incomplete board response")
    answer = json.loads("".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought")))
    if not isinstance(answer["html"], str):
        raise ValueError("Invalid board response")
    return answer


def authenticated_bili_data(request_url):
    url = urlsplit(request_url)
    if url.scheme != "https" or url.netloc != "api.bilibili.com" or url.path not in BILI_AUTH_PATHS:
        return None
    path = Path(os.getenv("PRONUNCIATION_BILI_SESSION_FILE", "/opt/englishgap/secrets/pronunciation-bili-session"))
    try:
        session = path.read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"[^\s;]+", session):
            return None
        try:
            guest = materials._bili_guest_cookie()
        except (OSError, ValueError):
            guest = ""
        cookie = f"{guest}; SESSDATA={session}" if guest else f"SESSDATA={session}"
        headers = {"User-Agent": materials.BILI_UA, "Referer": "https://www.bilibili.com/",
                   "Origin": "https://www.bilibili.com",
                   "Cookie": cookie}
        response = httpx.get(request_url, headers=headers,
                             timeout=20, follow_redirects=False, trust_env=False)
        response.raise_for_status()
        result = response.json()
        if result.get("code") == 0 and isinstance(result.get("data"), dict):
            return result["data"]
        log.info("Pronunciation authenticated Bilibili lookup failed: %s", result.get("code"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, httpx.HTTPError) as exc:
        log.info("Pronunciation authenticated Bilibili lookup failed: %s", type(exc).__name__)
    return None


def stream_urls(stream):
    primary = stream.get("baseUrl") or stream.get("base_url")
    backup = stream.get("backupUrl") or stream.get("backup_url") or []
    return list(dict.fromkeys(url for url in [primary, *backup] if url))[:2]


def board_sources(streams, play_url):
    for height in (BOARD_PREFERRED_HEIGHT, BOARD_MIN_HEIGHT):
        candidates = [s for s in streams.get("video", []) if s.get("height") == height and stream_urls(s)]
        best = max(candidates, key=lambda s: s.get("bandwidth", 0), default={})
        for url in stream_urls(best):
            yield height, url
    # The guest DASH response can omit the 720p stream offered as a single MP4.
    result = materials._bili_get(play_url + "&fnval=1&qn=64").get("data") or {}
    segments = result.get("durl") or []
    if ((result.get("quality") or 0) >= 64 and len(segments) == 1 and segments[0].get("url")):
        yield BOARD_MIN_HEIGHT, segments[0]["url"]


def board_frame_height(path):
    if not path.is_file():
        return 0
    with path.open("rb") as image:
        header = image.read(24)
    if len(header) != 24 or not header.startswith(b"\x89PNG\r\n\x1a\n") or header[12:16] != b"IHDR":
        return 0
    return int.from_bytes(header[20:24], "big")


def board_text(board):
    parser = BoardRuns()
    parser.feed(board["html"])
    parser.close()
    runs = parser.runs
    while runs and runs[-1].get("break"):
        runs.pop()
    return " ".join("".join(r.get("text", " ") for r in runs).split()), runs


def transcribe(wav):
    """Whole-episode Aliyun fun-asr: [{"t", "b", "e", "p"}], English per word and Chinese per character."""
    import asyncio
    import wave
    from . import clips
    with wave.open(str(wav), "rb") as w:
        pcm, rate = w.readframes(w.getnframes()), w.getframerate()
    return asyncio.run(asyncio.wait_for(clips._recognize_ws(pcm, rate), 900))


def download_video(streams, play_url, out):
    for height, url in board_sources(streams, play_url):
        try:
            out.write_bytes(materials._bili_get(url, raw=True))
            return height
        except OSError as exc:
            log.info("Pronunciation %sp download failed: %s", height, type(exc).__name__)
    raise ValueError("No playable 720p or better stream for pronunciation boards")


def time_boards(rows, transcript, s0, s1, source16, env):
    """Step 7: the transcript finds each board word; PocketSphinx refines the edges sentence by sentence."""
    length = s1 - s0
    heard_all = [{**w, "b": w["b"] - s0, "e": w["e"] - s0} for w in transcript]
    for row in rows:
        a, b = row["source"]
        row["words"] = WORD.findall(row["text"])
        heard = timing.english(heard_all, a - s0 - 1.0, b - s0 + 1.0)
        row["times"], row["how"] = timing.find_words(row["words"], heard)
        row["timed_by"] = ["transcript" if t else None for t in row["times"]]
    align_py = os.getenv("PRONUNCIATION_ALIGN_PYTHON", "/opt/englishgap/tools/pronunciation-align-v1/bin/python")
    script = config.BASE_DIR / "scripts" / "pronunciation_word_align.py"

    def sphinx(requests, name):
        if not requests:
            return []
        work = source16.parent
        write_json(work / f"{name}.json", requests)
        subprocess.run(["nice", "-n", "12", align_py, str(script), str(source16), str(work / f"{name}.json"),
                        str(work / f"{name}-times.json")], check=True, env=env, timeout=300)
        return read(work / f"{name}-times.json")

    first = [r for n, row in enumerate(rows)
             for r in timing.refine_requests(n, row["words"], row["times"], row["how"], row["text"], length)]
    retry = []
    for req, got in zip(first, sphinx(first, "sentences")):
        row = rows[req["board"]]
        span = slice(req["from"], req["to"])
        if timing.agrees(row["words"][span], row["times"][span], got):
            timing.apply((row["times"], row["timed_by"]), req, got)
        else:
            retry += timing.retry_requests(req, row["words"], row["times"], row["how"], length)
    for req, got in zip(retry, sphinx(retry, "runs")):
        row = rows[req["board"]]
        span = slice(req["from"], req["to"])
        if timing.agrees(row["words"][span], row["times"][span], got):
            timing.apply((row["times"], row["timed_by"]), req, got)
    for row in rows:
        a, b = row["source"]
        problems, row["notes"] = timing.checks(row["words"], row["times"], row["how"], a - s0, b - s0)
        row["problems"] += problems
        if row["times"] and all(row["times"]):
            row["times"] = timing.tidy(row["times"])
    for prev, row in zip(rows, rows[1:]):
        # 对话交接时后一个人常在前一个人说完前开口（重叠零点几秒）；超过 1 秒说明认错了位置
        if prev["times"] and row["times"] and prev["times"][-1] and row["times"][0] and \
                row["times"][0][0] < prev["times"][-1][1] - 1.0:
            row.setdefault("notes", []).append("overlaps the previous board by more than 1 s")


def build(video, media=None):
    """One lesson: full source audio + every teaching board, each word timed on the source audio.

    media: optional local files {"audio": path, "video": path} (batch previews); otherwise downloaded."""
    media = media or {}
    bvid = video["bvid"]
    dest = folder(bvid)
    dest.mkdir(exist_ok=True, parents=True)
    view_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
    view = authenticated_bili_data(view_url) or materials._bili_get(view_url)["data"]
    if int(view["owner"]["mid"]) != AUTHOR or not 0 < view["duration"] <= materials.MAX_LINK_MINUTES * 60:
        raise LessonNeedsReview("unexpected_video")
    play_url = f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={view['cid']}"
    signed = authenticated_bili_data(play_url + "&fnval=16&qn=80&fourk=1") or {}
    streams = signed.get("dash") or {}
    if not streams.get("audio"):
        streams = materials._bili_get(play_url + "&fnval=16")["data"]["dash"]
    ff = [config.FFMPEG, "-nostdin", "-v", "error", "-threads", "1"]
    scripts = config.BASE_DIR / "scripts"
    runtime = Path(os.getenv("PRONUNCIATION_STT_DIR", "/opt/englishgap/tools/pronunciation-stt"))
    command = ["nice", "-n", "12", str(runtime / "venv/bin/python")]
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    with TemporaryDirectory(dir=dest, prefix="original-") as tmp:
        work = Path(tmp)
        movie = Path(media["audio"]) if media.get("audio") else work / "audio"
        if not media.get("audio"):
            stream = max(streams["audio"], key=lambda s: s["bandwidth"])
            for url in stream_urls(stream):
                try:
                    movie.write_bytes(materials._bili_get(url, raw=True))
                    break
                except OSError as exc:
                    log.info("Pronunciation audio download failed: %s", type(exc).__name__)
            else:
                raise OSError("No downloadable original audio stream")
        wav = work / "mono.wav"
        subprocess.run([*ff, "-i", str(movie), "-ar", "16000", "-ac", "1", str(wav)], check=True, timeout=240)
        # ② 声音骨架：完整原素材在哪、中间每次重放（本机算）
        skel_path = dest / SKELETON
        if not skel_path.exists():
            out = work / "skeleton"
            subprocess.run([*command, str(scripts / "pronunciation_skeleton.py"), str(wav), str(out)],
                           check=True, timeout=900, env=env, stdout=subprocess.DEVNULL)
            write_json(skel_path, read(out / "skeleton.json"))
        skeleton = read(skel_path)
        if not (skeleton.get("source") or {}).get("found"):
            raise LessonNeedsReview("no_full_source")
        s0, s1 = skeleton["source"]["source"]
        # ③ 整期转写
        transcript_path = dest / TRANSCRIPT
        if not transcript_path.exists():
            write_json(transcript_path, transcribe(wav))
        transcript = read(transcript_path)
        # ④ 讲解段：强重放分段 + 段里第一个中文字
        segs = timing.segments(skeleton, transcript)
        if not segs:
            raise LessonNeedsReview("no_board")
        if any(seg["cue"] is None for seg in segs):
            raise LessonNeedsReview("segment_without_chinese")
        # ⑤ 每段选一张手绘最少的板书帧（本机算），截原尺寸 PNG
        cues = [seg["cue"] for seg in segs]
        picks = read(dest / FRAMES, {})
        if picks.get("cues") != cues or not all(p["file"] and board_frame_height(dest / p["file"]) >= BOARD_MIN_HEIGHT
                                                for p in picks.get("frames", [])):
            movie_v = Path(media["video"]) if media.get("video") else work / "video"
            if not media.get("video"):
                download_video(streams, play_url, movie_v)
            write_json(work / "cues.json", cues)
            found = subprocess.run([*command, str(scripts / "pronunciation_board_frames.py"), str(movie_v),
                                    str(work / "cues.json"), str(dest)], check=True, timeout=1800, env=env,
                                   capture_output=True, text=True)
            picks = {"cues": cues, "frames": json.loads(found.stdout)}
            write_json(dest / FRAMES, picks)
        # ⑥ Hydrogen 读板书（按截图秒数缓存）
        rows = []
        for seg, pick in zip(segs, picks["frames"]):
            row = {"source": seg["source"], "window": seg["window"], "cue": seg["cue"], "problems": [],
                   "text": "", "runs": [], "annotations": []}
            rows.append(row)
            if not pick["file"] or pick["eligible"] < 10:
                row["problems"].append("no clean board frame")
                continue
            row["sample_second"], row["image"] = pick["picked"], pick["file"]
            cache = dest / (Path(pick["file"]).stem + ".json")
            if not cache.is_file():
                write_json(cache, recognize((dest / pick["file"]).read_bytes()))
            board = read(cache)
            row["text"], row["runs"] = board_text(board)
            row["annotations"] = board.get("annotations") or []
            if not WORD.search(row["text"]):
                row["problems"].append("no English read from the board")
        for prev, row in zip(rows, rows[1:]):
            if row["text"] and WORD.findall(row["text"].casefold()) == WORD.findall(prev["text"].casefold()):
                row["problems"].append("same board as the previous one")
        # ⑦ 对上原声：手机上点词播放的就是这段原素材（44.1 kHz）；对齐用同一段的 16 kHz，时间都从这段开头算
        with_audio, source16 = work / "playback.wav", work / "source16.wav"
        cut = ["-ss", f"{s0:.3f}", "-t", f"{s1 - s0:.3f}"]
        subprocess.run([*ff, *cut, "-i", str(movie), "-ac", "1", "-ar", "44100", str(with_audio)], check=True, timeout=120)
        subprocess.run([*ff, *cut, "-i", str(movie), "-ac", "1", "-ar", "16000", str(source16)], check=True, timeout=120)
        readable = [row for row in rows if WORD.search(row["text"])]
        time_boards(readable, transcript, s0, s1, source16, env)
        for row in rows:
            row.setdefault("times", [])
        with_audio.replace(dest / "original-v1.wav")
        problems = [f"board {n + 1}: {p}" for n, row in enumerate(rows) for p in row["problems"]]
        ready = bool(rows) and not problems and all(row["times"] and all(row["times"]) for row in rows)
        write_json(dest / "original-v1.json", {"lines": rows, "board_source": BOARD_SOURCE,
                                               "status": "ready" if ready else "needs_review", "problems": problems,
                                               "source": [s0, s1], "boards_expected": len(segs)})


def preparation_slot(now):
    day = now.date()
    if now.hour >= 22:
        return (day + timedelta(days=1)).isoformat(), True
    return day.isoformat(), now.hour < config.DAY_START_HOUR


def lesson_is_ready(doc, dest):
    lines = doc.get("lines") or []
    return (doc.get("status") == "ready" and bool(lines) and all(row.get("times") for row in lines)
            and (dest/"original-v1.wav").is_file())


def prepare():
    import fcntl
    home = root()
    (home/"days").mkdir(parents=True, exist_ok=True)
    pending = home/"pending"
    pending.mkdir(exist_ok=True)
    with (home/"job.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        day, can_select = preparation_slot(datetime.now(BEIJING))
        path = home/"days"/(day+".json")
        reservation = pending/(day+".json")
        if path.exists():
            return
        retry = home/"retry.json"
        last = read(retry, {})
        assigned = assignments()
        if not can_select and not reservation.exists() and last.get("day") != day:
            if not assigned or max(assigned) >= day:
                return
        if last.get("day") == day and time.time() < last["after"]:
            return
        write_json(retry, {"day": day, "after": time.time()+600})
        rejected_path = home/f"needs-review-{day}.json"
        rejected = read(rejected_path, {})
        item = read(reservation)
        if item and item["bvid"] in rejected:
            reservation.unlink(missing_ok=True)
            item = None
        if not item:
            used = {v["bvid"] for v in assigned.values()} | set(rejected)
            used.update(read(p)["bvid"] for p in pending.glob("????-??-??.json") if p.stem >= day)
            item = select_video(used)
            write_json(reservation, item)
        dest = folder(item["bvid"])
        manifest = dest/"original-v1.json"
        doc = read(manifest, {})
        if doc.get("board_source") != BOARD_SOURCE or (
                doc.get("status") != "needs_review" and not lesson_is_ready(doc, dest)):
            try:
                build(item)
                doc = read(manifest, {})
            except LessonNeedsReview as exc:
                doc = {"status": "needs_review", "reason": str(exc)}
        if lesson_is_ready(doc, dest):
            reservation.replace(path)
        elif doc.get("status") == "needs_review":
            rejected[item["bvid"]] = doc.get("reason", "board_or_word_alignment")
            write_json(rejected_path, rejected)
            reservation.unlink(missing_ok=True)
            log.warning("Pronunciation lesson skipped for %s: %s", day, rejected[item["bvid"]])

