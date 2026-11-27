"""Every spoken word with its time, from local whisper.cpp (CPU). Fallback for boards forced alignment can't place.

Usage: python pronunciation_asr_words.py <16 kHz mono wav> <model .bin> <out.json>
Output: [[word, start_seconds, end_seconds], ...] in order.
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np
from pywhispercpp.model import Model


def words(path, model_path):
    with wave.open(str(path), "rb") as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768
    model = Model(str(model_path), n_threads=2, print_progress=False, print_realtime=False)
    out = []
    # 一个词一段（token_timestamps + max_len=1 + split_on_word），时间单位是 10 毫秒
    for seg in model.transcribe(samples, language="en", token_timestamps=True, max_len=1, split_on_word=True):
        text = seg.text.strip()
        if text:
            out.append([text, round(seg.t0 / 100, 3), round(seg.t1 / 100, 3)])
    return out


if __name__ == "__main__":
    audio, model, dest = sys.argv[1:4]
    Path(dest).write_text(json.dumps(words(audio, model)), encoding="utf-8")
