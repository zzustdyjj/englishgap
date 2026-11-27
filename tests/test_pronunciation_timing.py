from app import pronunciation_timing as T


def rp(video, source, score=0.95):
    return {"video": list(video), "source": list(source), "seconds": round(video[1] - video[0], 2), "score": score}


def zh(t, ch="这"):
    return {"t": ch, "b": t, "e": t + 0.2, "p": ""}


def test_segments_follow_strong_replays_and_first_chinese():
    """983: replay A, board A, replay A+B (B is new), board B, then "listen once more" and the ending."""
    sk = {"source": {"found": True, "source": [2.68, 29.7], "ending_replay": [253.6, 280.62]},
          "replays": [rp((30.57, 46.95), (2.68, 19.06)), rp((141.7, 143.95), (23.7, 25.95), .67),
                      rp((142.87, 159.7), (2.68, 19.51)), rp((160.45, 170.89), (19.26, 29.7)),
                      rp((240.7, 253.13), (17.27, 29.7))],
          "groups": [{"video": [30.57, 46.95]}, {"video": [141.7, 172.2]}, {"video": [240.7, 253.13]}]}
    words = [zh(10), {"t": "Science", "b": 50.0, "e": 50.4, "p": ""}, zh(51.06), zh(176.01), zh(245)]
    segs = T.segments(sk, words)
    assert [s["source"] for s in segs] == [[2.68, 19.06], [19.06, 29.7]]
    assert [s["window"] for s in segs] == [[46.95, 142.87], [170.89, 240.7]]
    assert [s["cue"] for s in segs] == [51.06, 176.01]
    assert T.segments({"source": {"found": False}}, words) == []


def test_segment_without_chinese_has_no_cue():
    sk = {"source": {"found": True, "source": [0, 10], "ending_replay": [100, 110]},
          "replays": [rp((12, 22), (0, 10))], "groups": [{"video": [12, 22]}]}
    assert T.segments(sk, [])[0]["cue"] is None


def heard(*items):
    return [{"t": t, "b": b, "e": e} for t, b, e in items]


def test_find_words_same_spelling_numbers_and_joined_words():
    board = ["When", "I", "was", "13", "a", "housemaid"]
    h = heard(("When", 1.0, 1.2), ("I", 1.2, 1.3), ("was", 1.3, 1.5), ("thirteen", 1.5, 2.0),
              ("a", 2.0, 2.1), ("house", 2.1, 2.4), ("maid", 2.4, 2.8))
    times, how = T.find_words(board, h)
    assert how == ["same", "same", "same", "same", "same", "spelling"]
    assert times[3] == [1.5, 2.0] and times[5] == [2.1, 2.8]


def test_find_words_fills_unheard_and_shares_repeats():
    times, how = T.find_words(["in", "the", "ad", "didn't", "I", "oh"],
                              heard(("in", 1.0, 1.1), ("the", 1.1, 1.2), ("oh", 2.0, 2.2)))
    assert how[2:5] == ["filled"] * 3 and times[2][0] == 1.2 and times[4][1] == 2.0
    times, how = T.find_words(["Well", "I", "I", "really"], heard(("Well", 1.0, 1.2), ("I", 1.2, 1.4), ("really", 1.4, 1.8)))
    assert "shared" in how and all(times)


def test_refine_accepts_close_results_and_tolerates_short_words():
    words = ["When", "I", "was", "thirteen"]
    near = [[1.0, 1.2], [1.9, 1.95], [2.0, 2.2], [2.2, 2.8]]
    assert T.agrees(words, near, [[0.95, 1.2], [1.2, 1.3], [1.95, 2.2], [2.2, 2.7]])  # only "I" is far
    assert not T.agrees(words, near, [[0.1, 0.3], [0.3, 0.4], [0.4, 0.6], [0.6, 0.9]])
    assert T.sentences("Oh, yes. I know! Fine") == [(0, 2), (2, 4), (4, 5)]


def test_checks_block_only_misread_boards():
    assert T.checks(["a", "b"], [[0, 0.03], [0.3, 0.6]], ["same", "same"], 0, 1) == ([], [])
    problems, notes = T.checks(["a", "b", "c", "d"], [[0, 0.3], [0.3, 0.31], [0.31, 0.32], [0.32, 0.6]],
                               ["same", "filled", "filled", "same"], 0, 1)
    assert problems == [] and any("squeezed" in n for n in notes)  # main words right: still goes out
    problems, _ = T.checks(["a", "b", "c"], [[0, 0.1], [0.1, 0.2], [0.2, 0.3]], ["filled", "filled", "same"], 0, 1)
    assert problems and "found only 1/3" in problems[0]


def test_tidy_keeps_starts_moving_forward():
    assert T.tidy([[1.0, 1.2], [0.9, 1.3], [1.4, 1.41]]) == [[1.0, 1.2], [1.0, 1.3], [1.4, 1.43]]


def test_contractions_and_split_words_988():
    """988: the board says "We're unpacking my", the transcript heard "We are unpack ing my"."""
    times, how = T.find_words(["We’re", "unpacking", "my", "carry"],
                              heard(("We", 1.56, 1.72), ("are", 1.72, 1.96), ("unpack", 1.96, 2.48),
                                    ("ing", 2.48, 3.28), ("my", 3.28, 4.8), ("carry", 4.8, 5.0)))
    assert how == ["spelling", "spelling", "same", "same"]
    assert times[0] == [1.56, 1.96] and times[1] == [1.96, 3.28]


def test_unheard_words_take_the_transcript_words_left_between_neighbours():
    times, how = T.find_words(["so", "Philip", "hi"],
                              heard(("so", 1.0, 1.2), ("Felipe", 1.3, 1.9), ("hi", 2.0, 2.2)))
    assert how[1] == "filled" and times[1] == [1.3, 1.9]
