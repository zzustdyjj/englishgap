"""Find likely replays of the opening material using audio only, at 50 ms resolution."""
import argparse
import json
import wave
from pathlib import Path

import numpy as np

from pronunciation_replays import features


def scan(path):
    hz = 20
    width = 2 * hz
    hop = hz // 2
    with wave.open(str(path), "rb") as audio:
        duration = audio.getnframes() / audio.getframerate()
        reference = features(audio, 0, min(90, duration))
        runs = []
        # Short independent blocks bound memory even for long lessons.
        for start in range(0, int(duration), 12):
            rows = features(audio, start, min(duration, start + 14))
            if min(len(reference), len(rows)) < width:
                continue
            similarities = rows @ reference.T
            for offset in range(0, min(12 * hz, len(rows) - width + 1), hop):
                replay = start * hz + offset
                n = min(len(reference) - width + 1, replay - width)
                if n <= 0:
                    continue
                excerpt = rows[offset:offset + width]
                if np.linalg.norm(excerpt.std(axis=0)) < .24:
                    continue
                scores = sum(similarities[offset+i, i:i+n] for i in range(width)) / width
                peak = scores.max()
                if peak < .93:
                    continue
                # When an episode replays the opening twice, prefer its earliest copy.
                original = int(np.flatnonzero(scores >= max(.93, peak - .018))[0])
                source, target = original / hz, replay / hz
                if runs:
                    last = runs[-1]
                    same = abs((source - target) - (last["source"] - last["replay"])) <= .16
                    if same and target <= last["replay"] + last["seconds"] + .5:
                        last["seconds"] = target + width / hz - last["replay"]
                        continue
                runs.append({"source": source, "replay": target, "seconds": width / hz})
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    print(json.dumps(scan(args.wav)))
