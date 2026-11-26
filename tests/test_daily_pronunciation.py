from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

def test_menu_and_all_lesson_resources_require_owner_on_preview_channel(monkeypatch):
    from app.api import pronunciation as pn
    app = FastAPI()
    identity = {"id": "owner", "username": "first001"}
    @app.middleware("http")
    async def verified_session(request: Request, call_next):
        request.state.account = identity
        return await call_next(request)
    app.include_router(pn.router)
    c = TestClient(app)
    monkeypatch.setattr(pn.config, "ACCOUNTS_ENABLED", True)
    monkeypatch.setenv("ENGLISHGAP_CHANNEL", "first001")
    paths = ["course", "videos", "reader.js", "reader.css", "audio/last-percent/full", "audio/last-percent/1"]
    for path in paths:
        assert c.get("/api/pronunciation/" + path).status_code == 200
    assert c.get("/api/pronunciation/audio/last-percent/123").status_code == 404
    for name in ["cheng", "mma", "sunny", "new-user"]:
        identity.update(id="another", username=name)
        for path in paths:
            assert c.get("/api/pronunciation/" + path + "?username=first001").status_code == 404
    identity.clear()
    assert c.get("/api/pronunciation/course").status_code == 404
    identity.update(id="owner", username="first001")
    for channel in ["mma", "stable"]:
        monkeypatch.setenv("ENGLISHGAP_CHANNEL", channel)
        assert c.get("/api/pronunciation/course").status_code == 404


def test_daily_rotation_and_media(monkeypatch):
    from app.api import pronunciation as pn
    for delta in [0,1,6,7,14]:
        day = pn.START + timedelta(days=delta)
        monkeypatch.setattr(pn.daily, "day_key", lambda: day.isoformat())
        course = pn.course()
        assert course["today"]["id"] == course["lessons"][delta % 7]["id"]
        assert len(course["archive"]) == min(6, delta)
        assert len({x["id"] for x in [course["today"], *course["archive"]]}) == len(course["archive"])+1
    for lesson in course["lessons"]:
        assert all(not r.get("target") or r["target"] in r["en"] for r in lesson["lines"])
        for part in ["full", *range(len(lesson["lines"]))]:
            assert (pn.ROOT/"audio"/lesson["id"]/f"{part}.mp3").stat().st_size > 2000
