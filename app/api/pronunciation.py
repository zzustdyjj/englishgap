"""Daily pronunciation reader, private preview for the authenticated owner."""
import json
import os
from datetime import date, datetime, timedelta
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response

from .. import config, daily, daily_pronunciation as video_daily, lee_pronunciation as feed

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


@router.get("/feed/today")
def feed_today():
    now = datetime.now(feed.BEIJING)
    day = daily.day_key(now)
    next_cutover = daily.day_start(now).replace(tzinfo=now.tzinfo) + timedelta(days=1)
    refresh_after = max(1, int((next_cutover - now).total_seconds()) + 1)
    assigned = feed.assignments(through=day)
    video = assigned.get(day)
    days = {v["bvid"]: key for key, v in assigned.items()}
    if not video:
        refresh_after = min(refresh_after, 120)
        previous = [key for key in assigned if key < day]
        if not previous:
            return {"day": day, "video": None, "lines": [], "status": "unprepared", "lesson_days": days,
                    "refresh_after": refresh_after}
        day = max(previous)
        video = assigned[day]
    return {"day": day, "video": video, **lesson(video["bvid"]), "lesson_days": days, "refresh_after": refresh_after}


def lesson(bvid, preview=False):
    """The reader's view of one prepared episode. The daily feed only shows ready lessons' lines; the preview
    (owner acceptance) also shows lessons that need review, with what is wrong."""
    doc = feed.read(video_daily.folder(bvid) / "original-v1.json", {})
    status = doc.get("status", "unprepared")
    rows = doc.get("lines", []) if status == "ready" or preview else []
    lines = [{"text": r["text"], "runs": r.get("runs", []),
              "word_count": len(r["times"]) if r.get("times") and all(r["times"]) else 0,
              "board_image": f"/api/pronunciation/board/{bvid}/{i}" if r.get("image") else None,
              "annotations": r.get("annotations", []), "problems": r.get("problems", []), "notes": r.get("notes", []) if preview else [],
              "original": f"/api/pronunciation/original/{bvid}/{i}"} for i, r in enumerate(rows)]
    out = {"status": status, "lines": lines}
    if preview:
        out["problems"] = doc.get("problems", []) or ([doc["reason"]] if doc.get("reason") else [])
    return out


@router.get("/feed/lesson/{bvid}")
def feed_lesson(bvid: str):
    try:
        video_daily.folder(bvid)
    except ValueError:
        raise HTTPException(404)
    return lesson(bvid, preview=True)


@router.get("/board/{bvid}/{line}")
def board_image(bvid: str, line: int):
    try:
        dest = video_daily.folder(bvid)
    except ValueError:
        raise HTTPException(404)
    lines = feed.read(dest / "original-v1.json", {}).get("lines", [])
    if not 0 <= line < len(lines) or not lines[line].get("image"):
        raise HTTPException(404)
    image = dest / lines[line]["image"]
    if image.parent != dest or not image.is_file():
        raise HTTPException(404)
    return FileResponse(image, media_type="image/png")


@router.get("/original/{bvid}/{line}/{first}/{last}")
def original_clip(bvid: str, line: int, first: int, last: int):
    import io
    import wave
    try:
        dest = video_daily.folder(bvid)
    except ValueError:
        raise HTTPException(404)
    track = feed.read(dest / "original-v1.json", {})
    lines = track.get("lines", [])
    if not 0 <= line < len(lines):
        raise HTTPException(404)
    times = lines[line].get("times") or []
    if not 0 <= first <= last < len(times) or not all(times[first:last + 1]):
        raise HTTPException(404)
    with wave.open(str(dest / "original-v1.wav"), "rb") as source:
        rate = source.getframerate()
        a, b = times[first][0], times[last][1]
        if b - a < 0.15:  # a lone weak word (a, I) is 30-40 ms: give the ear a little around it
            a, b = max(0.0, (a + b) / 2 - 0.075), (a + b) / 2 + 0.075
        start = round(rate * a)
        stop = min(source.getnframes(), round(rate * b))
        if not 0 <= start < stop:
            raise HTTPException(404)
        source.setpos(start)
        data = source.readframes(stop - start)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as output:
            output.setparams(source.getparams())
            output.writeframes(data)
    return Response(buf.getvalue(), media_type="audio/wav")





@router.get("/feed/videos")
def feed_videos():
    recent = feed.read(feed.root() / "catalog.json", [])
    day = daily.day_key(datetime.now(feed.BEIJING))
    unique = {v["bvid"]: v for v in [*recent, *feed.assignments(through=day).values()]}
    return [{"level": "Lee", "label": feed.LABEL, "episodes": list(unique.values())}]


@router.get("/feed/preview")
def feed_preview():
    """验收：批量预先做好的几期（scripts/pronunciation_preview_batch.py），主页面可以选期查看。"""
    return [{k: v.get(k) for k in ("bvid", "ep", "title", "cover", "seconds", "published", "status")}
            for v in feed.read(feed.root() / "preview.json", [])]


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
    return FileResponse(ROOT / "reader.js", media_type="application/javascript",
                        headers={"Cache-Control": "private, no-cache"})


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
