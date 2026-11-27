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
BOARD_SOURCE = "skeleton-v2-hydrogen"
BOARD_DELAY = 1.5  # 一组重放结束后多久截板书：+1 秒画面已是板书，老师的手写标记要到 +3 秒以后才出现
ENDING_GAP = 2.0  # 离片尾完整回放这么近的一组是「再完整听一遍」的引子，后面没有新板书
SKELETON = "lee-skeleton-v2.json"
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


STRONG = 0.85  # 真重放：分数够高、够长；零星的弱匹配多半是老师讲解时念到原句


def board_plan(skeleton):
    """声音骨架（scripts/pronunciation_skeleton.py）→ 每块板书在哪一秒截图、讲的是原素材哪一段。

    骨架：片头、片尾各完整放一遍原素材（source / ending_replay），中间每次重放（replays：视频时间 ↔ 原素材时间）。
    相隔不到 3 秒的重放合成一组（先放上一段、紧接着放新的一段）。一组里强匹配的重放放到原素材最远的地方，
    就是这一组新讲到的位置；组结束后 1.5 秒截板书。紧挨片尾回放的一组是「再完整听一遍」的引子，没有新板书；
    没有讲到新内容的组（只是复习前面）也不算。"""
    src = skeleton.get("source") or {}
    if not src.get("found"):
        return []
    s0, s1 = src["source"]
    ending = src["ending_replay"][0]
    groups = []
    for r in sorted(skeleton.get("replays") or [], key=lambda r: r["video"][0]):
        if groups and r["video"][0] - max(p["video"][1] for p in groups[-1]) <= 3.0:
            groups[-1].append(r)
        else:
            groups.append([r])
    plan, prev = [], s0
    for parts in groups:
        strong = [p for p in parts if p["score"] >= STRONG and p["seconds"] >= 4]
        if not strong:
            continue
        end = max(p["video"][1] for p in parts)
        # 讲到哪里：组里 4 秒以上的重放放到原素材最远的地方（配了音乐、分数偏低的长重放也算；2 秒的零星匹配不算）
        reached = min(s1, max(p["source"][1] for p in parts if p["seconds"] >= 4))
        if ending - end <= ENDING_GAP or reached <= prev + 1:
            continue
        plan.append({"second": round(end + BOARD_DELAY, 2), "source": [round(prev, 2), round(reached, 2)]})
        prev = reached
    if plan:
        plan[-1]["source"][1] = round(s1, 2)  # 板书合起来是整段原素材：最后一块讲到结尾
    return plan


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
        frame = work / f"board-{sec:.2f}.png"
        frame.unlink(missing_ok=True)
        subprocess.run([*ff, "-y", "-ss", str(sec), "-i", str(movie), "-frames:v", "1",
                        "-threads", "1", str(frame)], check=True, timeout=90)
        if board_frame_height(frame) < minimum:
            raise ValueError("Board capture below the requested resolution")


def read_boards(dest, work, streams, ff, seconds, play_url):
    missing = [sec for sec in seconds if board_frame_height(dest/f"board-{sec:.2f}.png") < BOARD_MIN_HEIGHT]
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
            stem = f"board-{sec:.2f}"
            (dest / (stem + ".json")).unlink(missing_ok=True)
            (work / (stem + ".png")).replace(dest / (stem + ".png"))
        log.info("Pronunciation captured new boards at %sp", board_frame_height(dest/f"board-{missing[0]:.2f}.png"))
    rows = []
    seen = set()
    for sec in seconds:
        stem = f"board-{sec:.2f}"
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
        # 声音骨架：完整原素材在哪、每组重放之后哪一秒是板书（全在本机算，不调模型）
        skel_path = dest / SKELETON
        if not skel_path.exists():
            out = work / "skeleton"
            subprocess.run([*command, str(scripts/"pronunciation_skeleton.py"), str(wav), str(out)],
                           check=True, timeout=900, env=env, stdout=subprocess.DEVNULL)
            write_json(skel_path, read(out/"skeleton.json"))
        skeleton = read(skel_path)
        if not (skeleton.get("source") or {}).get("found"):
            raise LessonNeedsReview("no_full_source")
        s0, s1 = skeleton["source"]["source"]
        plan = board_plan(skeleton)
        if not plan:
            raise LessonNeedsReview("no_board")
        # 手机上点词播放的原声：完整原素材这一段（44.1 kHz）；对齐用同一段的 16 kHz，时间都从这段开头算
        with_audio, source16 = work / "playback.wav", work / "source16.wav"
        cut = ["-ss", f"{s0:.3f}", "-t", f"{s1 - s0:.3f}"]
        subprocess.run([*ff, *cut, "-i", str(movie), "-ac", "1", "-ar", "44100", str(with_audio)], check=True, timeout=120)
        subprocess.run([*ff, *cut, "-i", str(movie), "-ac", "1", "-ar", "16000", str(source16)], check=True, timeout=120)
        rows = read_boards(dest, work, streams, ff, [b["second"] for b in plan], play_url)
        window = {b["second"]: b["source"] for b in plan}
        align_py = os.getenv("PRONUNCIATION_ALIGN_PYTHON", "/opt/englishgap/tools/pronunciation-align-v1/bin/python")
        def align(parts):
            write_json(work/"text.json", parts)
            subprocess.run(["nice", "-n", "12", align_py, str(scripts/"pronunciation_word_align.py"),
                            str(source16), str(work/"text.json"), str(work/"times.json")],
                           check=True, env=env, timeout=300)
            return read(work/"times.json")
        # 先把所有板书按顺序连起来，和整段原素材一起对齐：板书合起来正好是整段原素材，不用猜每块的边界；
        # 再按词数拆回每块。整段对不上时，退回每块只和它讲的那段原声对齐（前后各多给 1.5 秒）
        times = []
        if rows:
            counts = [len(WORD.findall(row["text"])) for row in rows]
            whole = align([{"text": " ".join(row["text"] for row in rows), "start": 0.0, "end": s1 - s0}])[0]
            if whole and len(whole) == sum(counts):
                offset = 0
                for c in counts:
                    times.append(whole[offset:offset + c])
                    offset += c
            else:
                parts = []
                for row in rows:
                    a0, a1 = window[row["sample_second"]]
                    parts.append({"text": row["text"], "start": max(0.0, a0 - s0 - 1.5), "end": min(s1 - s0, a1 - s0 + 1.5)})
                times = align(parts)
        length = s1 - s0
        cards = []
        for row, bounds in zip(rows, times or [None for _ in rows]):
            valid = (bounds and len(bounds) == len(WORD.findall(row["text"])) and
                     all(0 <= a < b <= length + 0.01 for a, b in bounds))
            cards.append({**row, "times": bounds if valid else []})
        # 强制对齐放不上的板书（板书和实际说的有出入）：本机 whisper.cpp 听一遍原素材，按顺序把板书的词认到听到的词上
        if any(not c["times"] for c in cards):
            heard = work / "heard.json"
            try:
                subprocess.run([*command, str(scripts/"pronunciation_asr_words.py"), str(source16),
                                str(runtime/"base.bin"), str(heard)], check=True, timeout=600, env=env)
                said = read(heard)
                timing = _word_align_helpers()
                for c in cards:
                    if c["times"]:
                        continue
                    a0, a1 = window[c["sample_second"]]
                    words = [timing.spoken(w) for w in WORD.findall(c["text"])]
                    c["times"] = timing.by_recognition(words, said, max(0.0, a0 - s0 - 1.5), min(length, a1 - s0 + 1.5)) or []
                    c["timed_by"] = "recognition" if c["times"] else None
            except (OSError, subprocess.SubprocessError, ValueError) as exc:
                log.info("Pronunciation recognition fallback failed: %s", type(exc).__name__)
        with_audio.replace(dest/"original-v1.wav")
        # 合格：骨架里的每块板书都读出了字（一块没少），每块都对上了原声
        ready = bool(cards) and len(cards) == len(plan) and all(row["times"] for row in cards)
        write_json(dest/"original-v1.json", {"lines": cards, "board_source": BOARD_SOURCE,
                                              "status": "ready" if ready else "needs_review",
                                              "source": [s0, s1], "boards_expected": len(plan)})


def _word_align_helpers():
    """scripts/pronunciation_word_align.py 里的纯 Python 部分（插值、按识别结果认词）；PocketSphinx 只在对齐时才导入。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("pronunciation_word_align", config.BASE_DIR / "scripts" / "pronunciation_word_align.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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

