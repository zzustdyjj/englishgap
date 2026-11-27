"""Align written English to the original 16 kHz PCM using local PocketSphinx.

Each item is one board: {"text", "start", "end"} in seconds of the wav. Output per item: one [start, end] per
word of the text (same order and count as the text), or null if the board can't be aligned.

Words the dictionary doesn't know (names like Targaryen, numbers like 2012, brands) are left out of the
forced alignment; afterwards each one gets the gap between its aligned neighbours (split evenly when several
unknown words sit together). That keeps the word count equal to the text, so the phone can still select them.
"""
import json
from pathlib import Path
import re
import sys
import wave

WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
DIGITS = "zero one two three four five six seven eight nine".split()
MIN_WORD = 0.12  # an unknown word squeezed between neighbours with no gap still gets this much
MAX_WORD = 0.6  # an unknown word at the start or end of a board gets at most this much


def spoken(word):
    word = word.lower().replace("’", "'")
    if len(word) == 1 and word.isdigit():
        return DIGITS[int(word)]
    return word


def fill_unknown(known, words, start, end):
    """known: {index: [a, b]} for aligned words. Give every other index a slot between its neighbours."""
    out, i, n = [], 0, len(words)
    while i < n:
        if i in known:
            out.append(list(known[i])); i += 1
            continue
        j = i
        while j < n and j not in known:
            j += 1
        count = j - i
        left = out[-1][1] if out else None
        right = known[j][0] if j < n else None
        # 板书开头或结尾的生词：只有一边有邻居，最多给每个词 0.6 秒（不要吃掉前后多留的空白）
        if left is None:
            left = max(start, (right if right is not None else end) - MAX_WORD * count)
        if right is None:
            right = min(end, left + MAX_WORD * count)
        if right - left < MIN_WORD * count:  # no room: borrow from the neighbours' edges
            mid = (left + right) / 2
            left, right = max(start, mid - MIN_WORD * count / 2), min(end, mid + MIN_WORD * count / 2)
            if out:
                out[-1][1] = min(out[-1][1], round(left, 3))
            if j < n:
                known[j] = [max(known[j][0], round(right, 3)), known[j][1]]
        step = (right - left) / count
        for k in range(count):
            out.append([round(left + k * step, 3), round(left + (k + 1) * step, 3)])
        i = j
    return out


def align(wav, rows):
    from pocketsphinx import Decoder
    decoder = Decoder(lm=None, loglevel="ERROR")
    result = []
    for item in rows:
        words = [spoken(m[0]) for m in WORD.finditer(item["text"])]
        usable = [k for k, w in enumerate(words) if decoder.lookup_word(w)]
        start = int(item["start"] * wav.getframerate())
        end = min(wav.getnframes(), int(item["end"] * wav.getframerate()))
        if not words or end <= start or len(usable) < max(1, len(words) // 2):
            result.append(None)  # too few known words to anchor the rest
            continue
        requested = [words[k] for k in usable]
        wav.setpos(start)
        decoder.set_align_text(" ".join(requested))
        decoder.start_utt()
        decoder.process_raw(wav.readframes(end - start), full_utt=True)
        decoder.end_utt()
        seg = [s for s in (decoder.seg() or []) if not s.word.startswith(("<", "["))]
        # 解码器偶尔会漏掉一两个词（多为重复的词）：按顺序把对上的词认回去，漏掉的和生词一样插在邻居之间
        known, p = {}, 0
        for s in seg:
            w = s.word.split("(")[0]
            q = p
            while q < len(usable) and words[usable[q]] != w:
                q += 1
            if q == len(usable):
                continue
            known[usable[q]] = [round(item["start"] + s.start_frame / 100, 3),
                                round(min(item["end"], item["start"] + (s.end_frame + 1) / 100), 3)]
            p = q + 1
        if len(known) < 0.8 * len(words):
            result.append(None)  # too much missing to trust
            continue
        result.append(fill_unknown(known, words, item["start"], item["end"]) if len(known) < len(words)
                      else [known[k] for k in range(len(words))])
    return result


if __name__ == "__main__":
    audio, transcript, out = map(Path, sys.argv[1:4])
    with wave.open(str(audio), "rb") as wav:
        timings = align(wav, json.loads(transcript.read_text()))
    out.write_text(json.dumps(timings))
