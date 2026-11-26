"""Prepare one BigShot clip per level per learning day for the private preview."""
import json
import logging
import os
from datetime import date
from functools import lru_cache
from pathlib import Path
import re
import threading
import time

from . import config, daily, google_tts, pronunciation_scenes, tenant

START = date(2026, 11, 26)
CATALOG = Path(__file__).with_name("pronunciation") / "bigshot.json"
log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def pick(day):
    choices = level_choices(day)
    level = tuple(choices)[max(0, (date.fromisoformat(day) - START).days) % len(choices)]
    return level, choices[level]


def level_choices(day):
    elapsed = max(0, (date.fromisoformat(day) - START).days)
    return {g["level"]: g["episodes"][elapsed % len(g["episodes"])] for g in catalog()}


def folder(bvid):
    if not re.fullmatch(r"BV[0-9A-Za-z]{10}", bvid):
        raise ValueError("Invalid video ID")
    return config.DATA_DIR / "pronunciation-daily" / bvid


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_lesson(bvid, *, legacy=False):
    path = folder(bvid) / ("lesson-v2.json" if legacy else "boards-v1.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def prepare(day):
    for level, video in level_choices(day).items():
        try:
            prepare_video(day, video["bvid"])
        except Exception as exc:
            log.warning("Pronunciation preparation failed for %s %s: %s", day, level, type(exc).__name__)


def prepare_video(day, bvid):
    import fcntl  # production worker runs on Linux
    dest = folder(bvid)
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / "prepare.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if read_lesson(bvid) is not None:
            return
        attempt = dest / "attempt-boards-v1.json"
        previous = json.loads(attempt.read_text()) if attempt.exists() else {}
        if previous.get("day") == day and (previous["count"] >= 4 or time.time()-previous["time"] < 1800):
            return
        write_json(attempt, {"day":day,"time":time.time(),"count":1+(previous.get("count",0) if previous.get("day")==day else 0)})
        draft = dest / "board-text-v1.json"
        if not draft.exists():
            write_json(draft, pronunciation_scenes.extract(bvid))
        boards = json.loads(draft.read_text(encoding="utf-8"))
        lines = [board["text"] for board in boards]
        audio = [google_tts.synthesize(line) for line in lines]
        write_json(dest / "boards-v1.json", {"lines":lines, "audio":audio, "boards":boards})
        log.info("Pronunciation lesson ready: %s %s (%d lines)", day, bvid, len(lines))


def start():
    if os.getenv("ENGLISHGAP_CHANNEL") != "first001" or not config.ACCOUNTS_ENABLED or not google_tts.enabled():
        return
    def worker():
        with tenant.scope("owner"):
            while True:
                try:
                    prepare(daily.day_key())
                except Exception as exc:
                    log.warning("Daily pronunciation preparation failed: %s", type(exc).__name__)
                time.sleep(120)
    threading.Thread(target=worker, name="daily-pronunciation", daemon=True).start()
