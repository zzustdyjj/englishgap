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


from . import config, materials
from .daily_pronunciation import folder, write_json

AUTHOR = 131058159
LABEL = "英语老师Lee"
MODEL = "gemini-4-hydrogen"
PROMPT = Path(__file__).with_name("pronunciation") / "board_prompt.txt"
BOARD_SOURCE = "hydrogen-fixed8-original-v1-720p"
WAIT = 8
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
    return config.DATA_DIR / "pronunciation-daily" / "lee-feed-v1"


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


def capture_times(spans, duration):
    first = next((s["replay"] for s in spans if s["source"] < 3 and s["seconds"] >= 4), None)
    if first is None:
        return []
    closing = next((s["replay"] for s in spans if s["source"] < 3 and
                    s["seconds"] > first * .8 and s["replay"] > first * 2), duration)
    groups = []
    for s in spans:
        if s["source"] >= first or not first <= s["replay"] < closing:
            continue
        if groups:
            prev = groups[-1]
            gap = s["replay"] - prev["replay"] - prev["seconds"]
            drift = (s["replay"] - prev["replay"]) - (s["source"] - prev["source"])
            if s["source"] >= prev["source"] and gap <= 15 and abs(drift) <= 5:
                groups[-1] = s
                continue
        groups.append(s)
    return [end + WAIT for s in groups if (end := s["replay"] + s["seconds"]) + WAIT < closing]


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


def capture_board_frames(work, movie, ff, seconds, minimum):
    for sec in seconds:
        frame = work / f"hydrogen-8s-{sec:.2f}.png"
        frame.unlink(missing_ok=True)
        subprocess.run([*ff, "-y", "-ss", str(sec), "-i", str(movie), "-frames:v", "1",
                        "-threads", "1", str(frame)], check=True, timeout=90)
        if board_frame_height(frame) < minimum:
            raise ValueError("Board capture below the requested resolution")


def read_boards(dest, work, streams, ff, seconds, play_url):
    missing = [sec for sec in seconds if board_frame_height(dest/f"hydrogen-8s-{sec:.2f}.png") < BOARD_MIN_HEIGHT]
    if missing:
        movie = work / "video"
        for height, url in board_sources(streams, play_url):
            try:
                movie.write_bytes(materials._bili_get(url, raw=True))
                capture_board_frames(work, movie, ff, missing, height)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                log.info("Pronunciation %sp capture failed: %s", height, type(exc).__name__)
                continue
            break
        else:
            raise ValueError("No playable 720p or better stream for pronunciation boards")
        for sec in missing:
            stem = f"hydrogen-8s-{sec:.2f}"
            (dest / (stem + ".json")).unlink(missing_ok=True)
            (work / (stem + ".png")).replace(dest / (stem + ".png"))
        log.info("Pronunciation captured new boards at %sp", board_frame_height(dest/f"hydrogen-8s-{missing[0]:.2f}.png"))
    rows = []
    seen = set()
    for sec in seconds:
        stem = f"hydrogen-8s-{sec:.2f}"
        cache = dest / (stem + ".json")
        image = dest / (stem + ".png")
        if not cache.is_file():
            write_json(cache, recognize(image.read_bytes()))
        board = read(cache)
        parser = BoardRuns()
        parser.feed(board["html"])
        parser.close()
        runs = parser.runs
        while runs and runs[-1].get("break"):
            runs.pop()
        text = " ".join("".join(r.get("text", " ") for r in runs).split())
        key = tuple(WORD.findall(text.casefold()))
        if not key or key in seen:
            continue
        seen.add(key)
        rows.append({"text": text, "runs": runs, "sample_second": sec,
                     "annotations": board.get("annotations") or []})
    return rows


def build(video):
    """Cache one original waveform and a word index, independent of cloud speech services."""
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
    stream = max(streams["audio"], key=lambda s: s["bandwidth"])
    ff = [config.FFMPEG, "-nostdin", "-v", "error", "-threads", "1"]
    scripts = config.BASE_DIR / "scripts"
    runtime = Path(os.getenv("PRONUNCIATION_STT_DIR", "/opt/englishgap/tools/pronunciation-stt"))
    command = ["nice", "-n", "12", str(runtime / "venv/bin/python")]
    env = {**os.environ, "OPENBLAS_NUM_THREADS":"1", "OMP_NUM_THREADS":"1"}
    with TemporaryDirectory(dir=dest, prefix="original-") as tmp:
        work = Path(tmp)
        movie = work / "audio"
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
        scan_path = dest / "lee-audio-spans.json"
        if not scan_path.exists():
            scan = subprocess.check_output([*command, str(scripts/"pronunciation_audio_scan.py"), str(wav)],
                                           timeout=900, env=env)
            write_json(scan_path, json.loads(scan))
        spans = read(scan_path)
        anchor = next((s for s in spans if s["source"] < 3 and s["seconds"] >= 4), None)
        if not anchor:
            raise LessonNeedsReview("no_opening_repeat")
        opening_end = anchor["replay"] - anchor["source"]
        if not 1 < opening_end <= view["duration"]:
            raise LessonNeedsReview("invalid_opening")
        with_audio = work / "playback.wav"
        subprocess.run([*ff, "-i", str(movie), "-t", str(opening_end), "-ac", "1", "-ar", "44100",
                        str(with_audio)], check=True, timeout=120)
        rows = read_boards(dest, work, streams, ff, capture_times(spans, view["duration"]), play_url)
        align_py = os.getenv("PRONUNCIATION_ALIGN_PYTHON", "/opt/englishgap/tools/pronunciation-align-v1/bin/python")
        def timestamps(parts):
            write_json(work/"text.json", parts)
            subprocess.run(["nice", "-n", "12", align_py, str(scripts/"pronunciation_word_align.py"),
                            str(wav), str(work/"text.json"), str(work/"times.json")],
                           check=True, env=env, timeout=300)
            return read(work/"times.json")
        times = None
        if rows:
            joined = " ".join(r["text"] for r in rows)
            full = timestamps([{"text": joined, "start": 0, "end": opening_end}])[0]
            if full:
                times = []
                offset = 0
                for row in rows:
                    count = len(WORD.findall(row["text"]))
                    times.append(full[offset:offset+count])
                    offset += count
        cards = []
        for row, bounds in zip(rows, times or [[] for _ in rows]):
            valid = (bounds and len(bounds) == len(WORD.findall(row["text"])) and
                     all(0 <= a < b <= opening_end for a, b in bounds))
            cards.append({**row, "times": bounds if valid else []})
        with_audio.replace(dest/"original-v1.wav")
        ready = cards and all(row["times"] for row in cards)
        write_json(dest/"original-v1.json", {"lines": cards, "board_source": BOARD_SOURCE,
                                              "status": "ready" if ready else "needs_review"})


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

