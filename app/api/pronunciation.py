"""Daily pronunciation reader, private preview for the authenticated owner."""
import json
import os
from datetime import date, timedelta
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from .. import config, daily, daily_pronunciation as video_daily

ROOT = config.BASE_DIR / "app" / "pronunciation"
START = date(2026, 11, 26)
ANDROID_VERSION = "1.0.11"
ANDROID_PACKAGE = ROOT / "android" / f"SaturnEnglish-{ANDROID_VERSION}.apk"


def enabled(request: Request):
    account = getattr(request.state, "account", None) or {}
    return (os.getenv("ENGLISHGAP_CHANNEL") == "first001" and config.ACCOUNTS_ENABLED
            and account.get("id") == "owner" and account.get("username") == "first001")


def require_preview(request: Request):
    if not enabled(request):
        raise HTTPException(404)


router = APIRouter(prefix="/api/pronunciation", dependencies=[Depends(require_preview)])


@lru_cache(maxsize=1)
def lessons():
    return {row["id"]: row for row in json.loads((ROOT / "lessons.json").read_text(encoding="utf-8"))}


@router.get("/course")
def course():
    today = date.fromisoformat(daily.day_key())
    ids = list(lessons())
    elapsed = max(0, (today - START).days)
    recent = [{"day": (today - timedelta(days=i)).isoformat(), "id": ids[(elapsed-i) % len(ids)]}
              for i in range(min(elapsed + 1, len(ids)))]
    return {"today": recent[0], "archive": recent[1:], "lessons": list(lessons().values())}


@router.get("/videos")
def videos():
    return FileResponse(ROOT / "bigshot.json", media_type="application/json",
                        headers={"Cache-Control": "private, no-cache"})


def practice_for(bvid):
    marked = video_daily.read_lesson(bvid, "marked")
    if marked:
        lines = [
            {"text": row["text"], "runs": row["runs"],
             "audio": f"/api/pronunciation/clips/{bvid}/{i}?source=marked"}
            for i, row in enumerate(marked["lines"])
        ]
        return {"lines": lines, "status": "ready"}
    lesson = video_daily.read_lesson(bvid)
    if not lesson:
        return {"lines": [], "status": "unprepared"}
    lines = [{"text": text, "audio": f"/api/pronunciation/clips/{bvid}/{i}?source=confirmed"}
            for i, text in enumerate(lesson["lines"])]
    status = "ready" if lines else ("needs_review" if lesson.get("review") else "no_boards")
    return {"lines": lines, "status": status}


@router.get("/today")
def today_video():
    day = daily.day_key()
    level, video = video_daily.pick(day)
    choices = video_daily.level_choices(day)
    prepared = {key: practice_for(v["bvid"]) for key, v in choices.items()}
    lines = {key: result["lines"] for key, result in prepared.items()}
    return {"day": day, "level": level, "video": video, "lines": lines[level],
            "levels": choices, "practice": lines, "lesson_days": video_daily.lesson_days(day, choices),
            "status": {key: result["status"] for key, result in prepared.items()}}


@router.get("/prepared/{bvid}")
def prepared(bvid: str):
    try:
        return practice_for(bvid)
    except ValueError:
        raise HTTPException(404)


@router.get("/clips/{bvid}/{index}")
def demo_audio(bvid: str, index: int, source: str = "legacy"):
    try:
        lesson = video_daily.read_lesson(bvid, source)
    except ValueError:
        raise HTTPException(404)
    if not lesson or not 0 <= index < len(lesson["audio"]):
        raise HTTPException(404)
    return FileResponse(config.UPLOAD_DIR / lesson["audio"][index], media_type="audio/mpeg")


@router.get("/reader.js")
def reader_script():
    return FileResponse(ROOT / "reader.js", media_type="application/javascript")


@router.get("/android-release")
def android_release():
    if not ANDROID_PACKAGE.is_file():
        raise HTTPException(404)
    return {"version": ANDROID_VERSION, "url": "/android-update"}


@router.get("/android-preview.apk")
def android_preview():
    package = ANDROID_PACKAGE
    if not package.is_file():
        raise HTTPException(404)
    return FileResponse(package, filename=package.name, media_type="application/vnd.android.package-archive")


@router.get("/reader.css")
def reader_styles():
    return FileResponse(ROOT / "reader.css", media_type="text/css")


@router.get("/audio/{lesson_id}/{part}")
def audio(lesson_id: str, part: str):
    lesson = lessons().get(lesson_id)
    if not lesson or part not in {"full", *(str(i) for i in range(len(lesson["lines"])))}:
        raise HTTPException(404)
    return FileResponse(ROOT / "audio" / lesson_id / f"{part}.mp3", media_type="audio/mpeg")
