"""Word alignment: words the dictionary skips get a slot between their aligned neighbours."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("word_align", Path(__file__).parent.parent / "scripts" / "pronunciation_word_align.py")
wa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wa)


def test_unknown_word_takes_the_gap_between_neighbours():
    assert wa.fill_unknown({0: [0.0, 0.3], 2: [0.8, 1.0]}, ["a", "X", "b"], 0, 2) == [[0.0, 0.3], [0.3, 0.8], [0.8, 1.0]]


def test_unknown_words_at_the_edges_are_capped():
    out = wa.fill_unknown({1: [1.5, 1.7]}, ["X", "a", "Y", "Z"], 0, 4)
    assert out == [[0.9, 1.5], [1.5, 1.7], [1.7, 2.3], [2.3, 2.9]]  # 每个最多 0.6 秒，不吃掉前后多留的空白


def test_no_room_borrows_a_little_from_neighbours():
    out = wa.fill_unknown({0: [0.0, 0.3], 2: [0.3, 0.6]}, ["a", "X", "b"], 0, 1)
    assert len(out) == 3 and all(a < b for a, b in out) and out[1][1] - out[1][0] >= 0.11


def test_tidy_keeps_words_in_order():
    assert wa.tidy([[0.0, 0.3], [0.25, 0.2], [0.5, 0.6]], 0, 1) == [[0.0, 0.3], [0.3, 0.33], [0.5, 0.6]]


def test_recognition_fallback_maps_board_words_onto_heard_words():
    words = ["they", "are", "a", "help", "they", "are", "a", "help", "yeah"]
    heard = [["They", 1.0, 1.2], ["are", 1.2, 1.3], ["a", 1.3, 1.35], ["help.", 1.35, 1.7], ["Yeah.", 2.0, 2.3]]
    assert wa.by_recognition(words, heard, 0.5, 3.0) is None  # 板书写了两遍、只说了一遍：认上的不到七成
    out = wa.by_recognition(words[4:], heard, 0.5, 3.0)
    assert out[0] == [1.0, 1.2] and out[-1] == [2.0, 2.3]
