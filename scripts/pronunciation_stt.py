"""CPU-only batch transcriber. Called in its own whisper.cpp environment."""
import json
from pathlib import Path
import sys
import wave

import numpy as np
from pywhispercpp.model import Model


def transcribe(path, model_path, opening_end, reference_only=False):
    with wave.open(str(path), "rb") as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
        frames = wav.getnframes()
        if reference_only:
            frames = min(frames, 90 * 16000)
        samples = np.frombuffer(wav.readframes(frames), dtype="<i2")
    model = Model(str(model_path), n_threads=1, print_progress=False, print_realtime=False)
    rate = 16000
    opening = min(len(samples), int(opening_end * rate))
    if len(samples) - opening < rate // 2:
        opening = len(samples)
    rows = []
    # The presenter switches languages. Detect again after short quiet boundaries
    # instead of locking the entire episode to the opening speaker's language.
    pos = 0
    while pos < len(samples):
        limit = opening if pos < opening else len(samples)
        end = min(pos + 30 * rate, limit)
        if end < limit:
            window = samples[end - 5 * rate:end].astype(np.float32).reshape(-1, 320)
            end -= (len(window) - 1 - int(np.argmin((window * window).mean(axis=1)))) * 320
        chunk = samples[pos:end].astype(np.float32) / 32768
        if len(chunk) < rate // 4 or np.max(np.abs(chunk)) < .001:
            pos = end
            continue
        language = "en" if pos < opening else model.auto_detect_language(chunk, n_threads=1)[0][0]
        if reference_only and language != "en":
            break
        for seg in model.transcribe(chunk, language=language, detect_language=False,
                                    no_context=True, translate=False):
            start = max(0, seg.t0 / 100)
            stop = min(len(chunk) / rate, seg.t1 / 100)
            if seg.text.strip() and stop > start:
                rows.append({"start": round(pos / rate + start, 2),
                             "end": round(pos / rate + stop, 2), "text": seg.text.strip()})
        pos = end
    if not rows:
        raise ValueError("Empty transcription")
    return {"engine": "whisper.cpp/base-q5_1", "duration": len(samples) / rate,
            "opening_end": pos / rate if reference_only else opening / rate, "segments": rows}


if __name__ == "__main__":
    audio, weights, seconds, output = sys.argv[1:5]
    result = transcribe(Path(audio), Path(weights), float(seconds), "--reference" in sys.argv[5:])
    Path(output).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
