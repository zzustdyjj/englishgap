"""Daily pronunciation reader, private preview for the authenticated owner."""
import json
import os
from datetime import date, timedelta
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from .. import config, daily

ROOT = config.BASE_DIR / "app" / "pronunciation"
START = date(2026, 11, 26)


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


@router.get("/reader.js")
def reader_script():
    return FileResponse(ROOT / "reader.js", media_type="application/javascript")


@router.get("/reader.css")
def reader_styles():
    return FileResponse(ROOT / "reader.css", media_type="text/css")


@router.get("/audio/{lesson_id}/{part}")
def audio(lesson_id: str, part: str):
    lesson = lessons().get(lesson_id)
    if not lesson or part not in {"full", *(str(i) for i in range(len(lesson["lines"])))}:
        raise HTTPException(404)
    return FileResponse(ROOT / "audio" / lesson_id / f"{part}.mp3", media_type="audio/mpeg")
