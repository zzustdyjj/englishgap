"""Pick one clean board frame per teaching segment (avoids the teacher's hand-drawn circles and boxes).

Usage: python pronunciation_board_frames.py VIDEO CUES_JSON OUT_DIR
CUES_JSON: [cue seconds, ...] (the first Chinese character of each teaching segment).
Prints JSON: [{"cue", "picked", "eligible", "diff", "file"}, ...]; writes OUT_DIR/board-<picked>.png at full size.

For each cue: 31 frames from cue - 3 s to cue + 12 s, every 0.5 s, at 480x270.
- The per-pixel median of the 31 frames is what stays on screen; a frame where more than 6% of pixels differ
  from it by more than 40 is something else (transition, an inserted clip, the teacher) and is dropped.
- The median of the frames left is the board itself; hand-drawn marks only stay a second or two, so they vanish.
- The kept frame with the fewest pixels differing by more than 32 inside the text area wins (ties: earliest).
Needs numpy and ffmpeg.
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

W, H, N, STEP, BEFORE = 480, 270, 31, 0.5, 3.0
CROP = (slice(12, 230), slice(8, 472))
FF = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1"]


def frames(video, start):
    pick = "isnan(prev_selected_t)+gt(floor(t*2+0.000001),floor(prev_selected_t*2+0.000001))"
    raw = subprocess.run([*FF, "-ss", f"{start:.3f}", "-i", str(video), "-vf", f"select='{pick}',scale={W}:{H}",
                          "-frames:v", str(N), "-vsync", "0", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True, timeout=300).stdout
    n = len(raw) // (W * H * 3)
    return np.frombuffer(raw[:n * W * H * 3], dtype=np.uint8).reshape(n, H, W, 3)


def diff(stack, ref):
    return np.abs(stack.astype(np.int16) - ref.astype(np.int16)).max(axis=-1)


def choose(stack):
    """Index of the cleanest frame, how many frames were usable, its score."""
    median = np.median(stack, axis=0).astype(np.uint8)
    keep = [i for i in range(len(stack)) if (diff(stack[i:i + 1], median)[0] > 40).mean() < 0.06]
    if not keep:
        return None, 0, None
    ref = np.median(stack[keep], axis=0).astype(np.uint8)
    scores = [(int((diff(stack[i:i + 1], ref)[0][CROP] > 32).sum()), i) for i in keep]
    score, best = min(scores)
    return best, len(keep), score


def main(video, cues, out):
    out.mkdir(parents=True, exist_ok=True)
    result = []
    for cue in cues:
        start = max(0.0, cue - BEFORE)
        stack = frames(video, start)
        best, eligible, score = choose(stack) if len(stack) else (None, 0, None)
        if best is None:
            result.append({"cue": cue, "picked": None, "eligible": eligible, "diff": None, "file": None})
            continue
        picked = round(start + best * STEP, 2)
        name = f"board-{picked:.2f}.png"
        subprocess.run([*FF, "-y", "-ss", f"{picked:.3f}", "-i", str(video), "-frames:v", "1", str(out / name)],
                       check=True, timeout=120)
        result.append({"cue": cue, "picked": picked, "eligible": eligible, "diff": score, "file": name})
    return result


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()), Path(sys.argv[3]))))
