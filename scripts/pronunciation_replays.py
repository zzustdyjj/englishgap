"""Locate repeated original audio near teaching boards. Times are approximate."""
import json
from pathlib import Path
import sys
import wave

import numpy as np


def features(wav, start, stop):
    rate = wav.getframerate()
    # 50 ms steps. Pool spectral bins and remove gain so a quieter replay still matches.
    wav.setpos(min(wav.getnframes(), int(start * rate)))
    raw = np.frombuffer(wav.readframes(int((stop - start) * rate)), dtype="<i2")
    size = rate // 20
    frames = raw[:len(raw)//size*size].reshape(-1, size)
    spec = np.abs(np.fft.rfft(frames * np.hanning(size), axis=1))[:, 4:324]
    bands = np.log1p(spec.reshape(len(frames), 40, 8).mean(axis=2)).astype(np.float32)
    bands -= bands.mean(axis=1, keepdims=True)
    bands /= np.maximum(np.linalg.norm(bands, axis=1, keepdims=True), .001)
    return bands


def find_replays(path, boards):
    if not boards:
        return {}
    found = {}
    with wave.open(str(path), "rb") as wav:
        opening_end = min(120, max(0, boards[0] - 2))
        ref = features(wav, 0, opening_end)
        for t in boards:
            start = max(0, t - 32)
            recent = features(wav, start, t)
            similarity = recent @ ref.T
            # Compare the same spectrogram moving in lockstep for two seconds.
            # Multiple original plays are common. Choose the latest matching
            # portion near the board, excluding a window matching itself.
            width = 40
            if min(similarity.shape) < width:
                continue
            scores = sum(similarity[i:i+len(recent)-width+1, i:i+len(ref)-width+1] for i in range(width)) / width
            # Require the best distinct match, not the last passing window
            # (during a transition the board and the source can both be quiet).
            delta = start * 20 + np.arange(scores.shape[0])[:, None] - np.arange(scores.shape[1])
            scores[delta < width + 20] = -1
            row, col = np.unravel_index(np.argmax(scores), scores.shape)
            if scores[row,col] >= .94:
                found[str(t)] = {"original_second": col / 20,
                                 "replay_second": start + row / 20,
                                 "matched_seconds": width / 20}
    return found


if __name__ == "__main__":
    audio, times, output = sys.argv[1:]
    Path(output).write_text(json.dumps(find_replays(Path(audio), json.loads(times))), encoding="utf-8")
