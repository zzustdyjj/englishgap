from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

def test_menu_and_all_lesson_resources_require_owner_on_preview_channel(monkeypatch, tmp_path):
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
    package = tmp_path / "test.apk"
    monkeypatch.setattr(pn, "ANDROID_PACKAGE", package)
    assert c.get("/api/pronunciation/android-release").status_code == 404
    package.write_bytes(b"test")
    assert c.get("/api/pronunciation/android-release").json() == {"version":pn.ANDROID_VERSION,"url":"/android-update"}
    paths = ["course", "videos", "reader.js", "reader.css", "audio/last-percent/full", "audio/last-percent/1",
             "android-release", "android-preview.apk"]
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
        assert c.get("/api/pronunciation/today").status_code == 404
        assert c.get("/api/pronunciation/prepared/BV1JV4y1j7md").status_code == 404


def test_marked_cards_use_their_own_audio(monkeypatch, tmp_path):
    from app import daily_pronunciation as dp, tenant
    from app.api import pronunciation as pn
    monkeypatch.setattr(dp.config, "STORAGE_ROOT", tmp_path)
    bvid = "BV1JV4y1j7md"
    runs = [{"text": "hel"}, {"text": "p", "marks": ["s"]}]
    with tenant.scope("owner"):
        dest = dp.folder(bvid)
        dest.mkdir(parents=True)
        dp.write_json(dest / "confirmed-v1.json", {"lines": ["old"], "audio": ["old.mp3"]})
        assert pn.prepared(bvid)["lines"][0]["text"] == "old"
        dp.write_json(dest / "marked-v1.json", {
            "lines": [{"text": "help", "runs": runs}], "audio": ["full.mp3"]})
        assert pn.prepared(bvid)["lines"] == [{
            "text": "help", "runs": runs, "audio": f"/api/pronunciation/clips/{bvid}/0?source=marked"}]
        assert pn.demo_audio(bvid, 0, "marked").path.name == "full.mp3"
        assert pn.demo_audio(bvid, 0, "confirmed").path.name == "old.mp3"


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


def test_daily_video_by_teaching_board(monkeypatch, tmp_path):
    from app import daily_pronunciation as dp
    from app.api import pronunciation as pn
    from app import tenant
    monkeypatch.setattr(dp.config, "STORAGE_ROOT", tmp_path)
    day = dp.START
    sample = "I thought it was lost. There's another ticket in my coat."
    hard = dp.level_choices(day.isoformat())["Hard"]["bvid"]
    calls = []
    def extract(bvid, transcript):
        calls.append(bvid)
        return [] if bvid == hard else [{"sample_second":48, "text":sample}]
    monkeypatch.setattr(dp.pronunciation_scenes, "extract", extract)
    monkeypatch.setattr(dp.pronunciation_alignment, "analyze_audio", lambda *_: {
        "opening_end": 40, "repeat_spans": [{"source":2, "replay":42, "seconds":5}],
        "segments": [{"start": 2, "end": 10, "text": sample}]})
    monkeypatch.setattr(dp.google_tts, "synthesize", lambda text: text + ".mp3")
    monkeypatch.setattr(dp.daily, "day_key", day.isoformat)
    assert [dp.pick((day + timedelta(days=i)).isoformat())[0] for i in range(3)] == ["Easy","Normal","Hard"]
    for offset in (0, 1, 2, 4, 100, 555, 556, 557):
        key = (day + timedelta(days=offset)).isoformat()
        level, video = dp.pick(key)
        choices = dp.level_choices(key)
        assert set(choices) == {"Easy", "Normal", "Hard"} and choices[level] == video
    with tenant.scope("owner"):
        bvid = pn.today_video()["video"]["bvid"]
        assert not pn.today_video()["lines"] and not calls
        # Linux uses flock in production. HTTP reads never initiate generation.
        import sys
        if sys.platform != "win32":
            dp.prepare(day.isoformat())
            dp.prepare(day.isoformat())
            assert pn.prepared(bvid)["lines"][0]["text"] == sample
            assert pn.prepared(hard) == {"lines": [], "status": "no_boards"}
            assert calls == [v["bvid"] for v in dp.level_choices(day.isoformat()).values()]
        other = dp.pick((day + timedelta(days=1)).isoformat())[1]["bvid"]
        assert pn.prepared(other)["lines"] == []


def test_original_audio_confirms_board_and_rejects_teachers_example():
    from app.pronunciation_alignment import verify
    original = "I wanna grow up and help people."
    example = "The energy crisis affects everyone."
    asr = {"opening_end": 20, "segments": [
        {"start": 3, "end": 8, "text": original},
        {"start": 85, "end": 89, "text": example}]}
    boards = [{"sample_second": 44, "text": "I wanna grow-up-and help people."},
              {"sample_second": 86, "text": example}]
    accepted, review = verify(boards, asr)
    assert [b["text"] for b in accepted] == [original]
    assert accepted[0]["source_segment_start"] == 3
    assert [b["text"] for b in review] == [example]


def test_hub_dates_follow_daily_selection_even_without_practice_audio(monkeypatch, tmp_path):
    from app import daily_pronunciation as dp, tenant
    monkeypatch.setattr(dp.config, "STORAGE_ROOT", tmp_path)
    monkeypatch.setattr(dp, "prepare_video", lambda *_: None)
    with tenant.scope("owner"):
        first_day = dp.START.isoformat()
        second_day = (dp.START + timedelta(days=1)).isoformat()
        dp.prepare(first_day)
        dp.prepare(first_day)
        choices = dp.level_choices(second_day)
        dates = dp.lesson_days(second_day, choices)
        assert all(dates[v["bvid"]] == first_day for v in dp.level_choices(first_day).values())
        assert all(dates[v["bvid"]] == second_day for v in choices.values())
