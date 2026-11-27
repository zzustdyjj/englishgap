"""Align written English to the original 16 kHz PCM using local PocketSphinx."""
import json
from pathlib import Path
import re
import sys
import wave

from pocketsphinx import Decoder

WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
DIGITS = "zero one two three four five six seven eight nine".split()


def align(wav, rows):
    decoder = Decoder(lm=None, loglevel="ERROR")
    result = []
    for item in rows:
        requested = []
        for match in WORD.finditer(item["text"]):
            word = match[0].lower().replace("’", "'")
            if len(word) == 1 and word.isdigit():
                word = DIGITS[int(word)]
            requested.append(word)
        if not requested or any(not decoder.lookup_word(w) for w in requested):
            result.append(None)
            continue
        start = int(item["start"] * wav.getframerate())
        end = min(wav.getnframes(), int(item["end"] * wav.getframerate()))
        if end <= start:
            result.append(None)
            continue
        wav.setpos(start)
        decoder.set_align_text(" ".join(requested))
        decoder.start_utt()
        decoder.process_raw(wav.readframes(end - start), full_utt=True)
        decoder.end_utt()
        seg = [s for s in (decoder.seg() or []) if not s.word.startswith(("<", "["))]
        if [s.word.split("(")[0] for s in seg] != requested:
            result.append(None)
            continue
        result.append([[round(item["start"] + s.start_frame / 100, 3),
                        round(min(item["end"], item["start"] + (s.end_frame + 1) / 100), 3)] for s in seg])
    return result


if __name__ == "__main__":
    audio, transcript, out = map(Path, sys.argv[1:4])
    with wave.open(str(audio), "rb") as wav:
        timings = align(wav, json.loads(transcript.read_text()))
    out.write_text(json.dumps(timings))

