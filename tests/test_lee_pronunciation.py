from app.lee_pronunciation import BoardRuns, board_plan

import pytest


def test_overnight_slot_across_midnight():
    from datetime import datetime
    from app.lee_pronunciation import preparation_slot
    for instant, expected in [
        ("2026-11-30T21:59", ("2026-11-30", False)),
        ("2026-11-30T22:00", ("2026-12-01", True)),
        ("2026-12-01T00:00", ("2026-12-01", True)),
        ("2026-12-01T03:59", ("2026-12-01", True)),
        ("2026-12-01T04:00", ("2026-12-01", False)),
    ]:
        assert preparation_slot(datetime.fromisoformat(instant)) == expected


def test_retry_reserved_video_and_release_only_ready_lessons(tmp_path, monkeypatch):
    from datetime import datetime, timezone, timedelta
    import sys
    from types import SimpleNamespace
    import pytest
    from app import lee_pronunciation as feed
    from app.api import pronunciation as api

    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a: None))
    day = "2026-11-27"
    item = {"bvid":"BV1000000002"}
    prev = {"bvid":"BV1000000001"}
    dest = tmp_path / item["bvid"]
    dest.mkdir()
    (tmp_path/"days").mkdir()
    feed.write_json(tmp_path/"days"/"2026-11-26.json", prev)
    monkeypatch.setattr(feed, "root", lambda: tmp_path)
    monkeypatch.setattr(feed, "folder", lambda b: tmp_path/b)
    monkeypatch.setattr(api.video_daily, "folder", lambda b: tmp_path/b)
    monkeypatch.setattr(feed, "preparation_slot", lambda now: (day, True))
    monkeypatch.setattr(feed, "time", SimpleNamespace(time=lambda: 100))
    picks = []
    def pick(used):
        picks.append(used)
        return item
    monkeypatch.setattr(feed, "select_video", pick)
    def fail(video):
        raise OSError("temporary download error")
    monkeypatch.setattr(feed, "build", fail)
    with pytest.raises(OSError):
        feed.prepare()
    assert feed.assignments() == {"2026-11-26":prev}
    assert feed.read(tmp_path/"pending"/(day+".json")) == item
    feed.prepare()  # cooldown
    def build(video):
        assert video == item
        (dest/"original-v1.wav").touch()
        feed.write_json(dest/"original-v1.json", {"board_source":feed.BOARD_SOURCE,"status":"ready",
                        "lines":[{"text":"hi","times":[[0,1]]}]})
    monkeypatch.setattr(feed, "time", SimpleNamespace(time=lambda: 701))
    monkeypatch.setattr(feed, "build", build)
    feed.prepare()
    feed.prepare()
    assert picks == [{prev["bvid"]}]
    for hour, expected in [(3,prev),(4,item)]:
        instant = datetime(2026,11,27,hour,59 if hour == 3 else 0,tzinfo=timezone(timedelta(hours=8)))
        monkeypatch.setattr(api, "datetime", SimpleNamespace(now=lambda tz: instant))
        response = api.feed_today()
        assert response["video"] == expected
        assert (item["bvid"] in response["lesson_days"]) == (hour == 4)
        if hour == 4:
            assert response["status"] == "ready" and response["lines"][0]["word_count"] == 1


def r(video, source, score=0.95):
    return {"video": list(video), "source": list(source), "seconds": round(video[1] - video[0], 2), "score": score}


def test_board_plan_from_audio_skeleton():
    """第 991 期实测：两块板书；B 段那几次重放分数偏低但连着强重放，算一组；最后一组紧挨片尾回放，不算。"""
    skeleton = {"source": {"found": True, "source": [1.32, 51.12], "ending_replay": [300.44, 350.24]},
                "replays": [r((51.12, 65.12), (2.2, 16.2)), r((150.87, 168.62), (2.02, 19.77)),
                            r((171.37, 180.7), (22.52, 31.85), .61), r((175.77, 199.94), (26.92, 51.09), .68),
                            r((265.62, 268.14), (9.35, 11.87), .69), r((290.0, 299.9), (40.0, 51.0))]}
    assert board_plan(skeleton) == [{"second": 66.62, "source": [1.32, 16.2]},
                                    {"second": 201.44, "source": [16.2, 51.12]}]
    assert board_plan({"source": {"found": False}}) == []


def test_weak_last_replay_does_not_hide_a_board():
    """第 988 期：第二组最后是一段 2.6 秒的弱匹配；新讲到哪里要看强重放，不然第二块板书会被当成没讲新内容而丢掉。"""
    skeleton = {"source": {"found": True, "source": [0.0, 31.05], "ending_replay": [314.65, 345.7]},
                "replays": [r((31.23, 50.3), (0.0, 19.07)), r((157.8, 160.55), (3.33, 6.08), .62),
                            r((158.8, 176.55), (0.99, 18.74)), r((177.05, 190.18), (17.92, 31.05)),
                            r((187.98, 190.55), (3.54, 6.11), .69), r((301.3, 314.46), (17.89, 31.05))]}
    assert board_plan(skeleton) == [{"second": 51.8, "source": [0.0, 19.07]},
                                    {"second": 192.05, "source": [19.07, 31.05]}]


def test_board_runs_keep_letter_marks_and_line_breaks():
    parser = BoardRuns()
    parser.feed('<div>It <span style="font-size: 0.7em"><u>ha<del>d</del></u></span><br>worked.</div>')
    visible = parser.runs[:-1]
    assert visible == [{"text": "It "}, {"text": "ha", "marks": ["small","u"]},
                       {"text":"d","marks":["small","u","s"]}, {"break":True}, {"text":"worked."}]


def test_visual_rows_cache_model_response_and_keep_extra_marks(tmp_path, monkeypatch):
    from app import lee_pronunciation as feed

    image = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + (1280).to_bytes(4, "big") + (720).to_bytes(4, "big")
    (tmp_path / "board-10.00.png").write_bytes(image)
    calls = []
    def recognize(frame):
        calls.append(frame)
        return {"html": "<p>Wa<s>t</s>ch <small>it</small>.</p>",
                "annotations": [{"text": "it", "appearance": "圈出"}]}
    monkeypatch.setattr(feed, "recognize", recognize)
    first = feed.read_boards(tmp_path, tmp_path, {}, [], [10], "test")
    assert feed.read_boards(tmp_path, tmp_path, {}, [], [10], "test") == first
    assert calls == [image]
    assert first[0]["text"] == "Watch it."
    assert first[0]["annotations"][0]["appearance"] == "圈出"
    assert {"text": "t", "marks": ["s"]} in first[0]["runs"]


@pytest.mark.parametrize("full_height, expected_height", [(1080, 1080), (480, 720)])
def test_new_boards_prefer_full_hd_and_reject_mislabeled_stream(tmp_path, monkeypatch, full_height, expected_height):
    from pathlib import Path
    from app import lee_pronunciation as feed

    work = tmp_path / "work"
    work.mkdir()
    play = "https://api.bilibili.com/x/player/playurl?bvid=BV1000000002&cid=42"
    full = "https://example.bilivideo.com/full.m4s"
    fallback = "https://example.bilivideo.com/720.mp4"
    downloads = []
    recognized = []

    def request(url, raw=False):
        if not raw:
            assert url == play + "&fnval=1&qn=64"
            return {"data": {"quality": 64, "durl": [{"url": fallback}]}}
        downloads.append(url)
        return str(full_height if url == full else 720).encode()

    def ffmpeg(args, **kwargs):
        height = int(Path(args[args.index("-i") + 1]).read_bytes())
        Path(args[-1]).write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" +
                                  (1920).to_bytes(4, "big") + height.to_bytes(4, "big"))

    def recognize(frame):
        recognized.append(int.from_bytes(frame[20:24], "big"))
        return {"html": "<p>Watch it.</p>"}

    monkeypatch.setattr(feed.materials, "_bili_get", request)
    monkeypatch.setattr(feed.subprocess, "run", ffmpeg)
    monkeypatch.setattr(feed, "recognize", recognize)
    streams = {"video": [{"height": 1080, "bandwidth": 1, "baseUrl": full}]}
    assert feed.read_boards(tmp_path, work, streams, ["ffmpeg"], [10], play)[0]["text"] == "Watch it."
    assert downloads == ([full] if expected_height == 1080 else [full, fallback])
    assert recognized == [expected_height]


def test_full_hd_lookup_uses_credentials_only_for_play_api(tmp_path, monkeypatch):
    from app import lee_pronunciation as feed

    cookie = tmp_path / "session"
    cookie.write_text("test-session", encoding="utf-8")
    monkeypatch.setenv("PRONUNCIATION_BILI_SESSION_FILE", str(cookie))
    monkeypatch.setattr(feed.materials, "_bili_guest_cookie", lambda: "buvid3=test-guest")
    base = "https://api.bilibili.com/x/player/playurl?bvid=BV1000000002&cid=42&fnval=16&qn=80&fourk=1"
    data = {"dash": {"video": [{"height": 1080, "bandwidth": 80, "baseUrl": "full"}]}}

    def get(url, **kwargs):
        assert url == base
        assert kwargs["follow_redirects"] is False
        assert kwargs["headers"]["Cookie"] == "buvid3=test-guest; SESSDATA=test-session"
        return feed.httpx.Response(200, request=feed.httpx.Request("GET", url), json={"code": 0, "data": data})

    monkeypatch.setattr(feed.httpx, "get", get)
    assert feed.authenticated_bili_data(base) == data
    assert feed.authenticated_bili_data("https://example.org/other?bvid=BV1000000002") is None
    cookie.unlink()
    assert feed.authenticated_bili_data(base) is None


def test_select_video_uses_newest_listening_collection_if_uploads_return_412(tmp_path, monkeypatch):
    from urllib.error import HTTPError
    from urllib.parse import parse_qs, urlsplit
    from app import lee_pronunciation as feed

    used = {"BV1000000003"}
    latest_unused = {"bvid": "BV1000000002", "title": "Episode 2", "pubdate": 2, "duration": 400}
    latest_used = {"bvid": "BV1000000003", "title": "Episode 3", "pubdate": 3, "duration": 401}
    requested = []

    def request(url):
        route = urlsplit(url)
        endpoint = route.path.rsplit("/", 1)[-1]
        requested.append(endpoint)
        if endpoint == "recArchivesByKeywords":
            raise HTTPError(url, 412, "Precondition Failed", {}, None)
        if endpoint == "seasons_series_list":
            return {"data": {"items_lists": {"seasons_list": [
                {"meta": {"title": "听力合集2025", "ptime": 1, "season_id": 10}},
                {"meta": {"title": "听力合集2026", "ptime": 3, "season_id": 11}},
                {"meta": {"title": "其他合集", "ptime": 4, "season_id": 12}},
            ]}}}
        assert endpoint == "seasons_archives_list"
        assert parse_qs(route.query)["season_id"] == ["11"]
        return {"data": {"archives": [latest_unused, latest_used]}}

    monkeypatch.setattr(feed, "root", lambda: tmp_path)
    monkeypatch.setattr(feed, "authenticated_bili_data", lambda _: None, raising=False)
    monkeypatch.setattr(feed.materials, "_bili_get", request)
    assert feed.select_video(used)["bvid"] == latest_unused["bvid"]
    assert requested == ["recArchivesByKeywords", "seasons_series_list", "seasons_archives_list"]
    assert {v["bvid"] for v in feed.read(tmp_path/"catalog.json")} == {latest_unused["bvid"], latest_used["bvid"]}


def test_select_video_prefers_signed_creator_uploads(tmp_path, monkeypatch):
    from app import lee_pronunciation as feed

    episode = {"bvid": "BV1000000002", "title": "Episode 2", "pubdate": 2}
    def signed(url):
        assert "recArchivesByKeywords" in url
        return {"archives": [episode]}
    def no_guest(url):
        pytest.fail("Guest catalog must only run if authenticated lookup failed")

    monkeypatch.setattr(feed, "root", lambda: tmp_path)
    monkeypatch.setattr(feed, "authenticated_bili_data", signed, raising=False)
    monkeypatch.setattr(feed.materials, "_bili_get", no_guest)
    assert feed.select_video(set())["bvid"] == episode["bvid"]


def test_catalog_outage_recovers_after_cutover_and_skips_unsuitable_video(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
    from app import lee_pronunciation as feed

    if sys.platform == "win32":
        monkeypatch.setitem(sys.modules, "fcntl", SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a: None))
    day = "2026-11-28"
    items = ({"bvid": "BV1000000001"}, {"bvid": "BV1000000002"})
    monkeypatch.setattr(feed, "root", lambda: tmp_path)
    monkeypatch.setattr(feed, "folder", lambda bvid: tmp_path/bvid)
    monkeypatch.setattr(feed, "preparation_slot", lambda now: (day, True))
    clock = SimpleNamespace(time=lambda: 100)
    monkeypatch.setattr(feed, "time", clock)

    def catalog_unavailable(_):
        raise OSError("temporary catalog outage")
    monkeypatch.setattr(feed, "select_video", catalog_unavailable)
    with pytest.raises(OSError):
        feed.prepare()
    monkeypatch.setattr(feed, "preparation_slot", lambda now: (day, False))

    def choose(used):
        return next(item for item in items if item["bvid"] not in used)
    def build(item):
        dest = feed.folder(item["bvid"])
        dest.mkdir()
        ready = item == items[1]
        feed.write_json(dest/"original-v1.json", {"board_source":feed.BOARD_SOURCE,
                        "status":"ready" if ready else "needs_review",
                        "lines":[{"text":"hi","times":[[0,1]]}] if ready else []})
        if ready:
            (dest/"original-v1.wav").touch()
    monkeypatch.setattr(feed, "select_video", choose)
    monkeypatch.setattr(feed, "build", build)
    clock.time = lambda: 701
    feed.prepare()
    assert feed.assignments() == {}
    assert not (tmp_path/"pending"/(day+".json")).exists()
    clock.time = lambda: 1302
    feed.prepare()
    assert feed.assignments() == {day:items[1]}

