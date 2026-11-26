"""Prepare the original course audio offline. Usage: python -m scripts.build_pronunciation LESSONS_JSON OUTPUT_DIR"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import subprocess
import tempfile

from app import clips, config, google_tts


def letters(text):
    return re.sub("[^a-z0-9]", "", text.lower())


def boundaries(lines, words, length):
    """Place each cut in the gap between the last and first ASR words of adjacent sentences."""
    observed, owner = clips._chars(words)
    targets = [letters(line["en"]) for line in lines]
    expected = "".join(targets)
    match = SequenceMatcher(None, expected, observed, autojunk=False)
    if match.ratio() < .90:
        raise ValueError("transcript mismatch")
    matched = {a+i: owner[b+i] for a, b, n in match.get_matching_blocks() for i in range(n)}
    marks = [0.0]
    position = 0
    for target in targets[:-1]:
        position += len(target)
        before = next((matched[p] for p in range(position-1, position-5, -1) if p in matched), None)
        after = next((matched[p] for p in range(position, position+4) if p in matched), None)
        if before is None or after is None or before >= after:
            raise ValueError("sentence boundary needs review")
        marks.append((words[before]["e"] + words[after]["b"]) / 2)
    marks.append(length)
    if any(b-a < .7 for a,b in zip(marks,marks[1:])):
        raise ValueError("invalid sentence timing")
    return marks


def build(lesson, output):
    folder = output / lesson["id"]
    folder.mkdir(parents=True, exist_ok=True)
    lines = lesson["lines"]
    source = config.UPLOAD_DIR / google_tts.synthesize(" ".join(row["en"] for row in lines), .9)
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(source), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"])
    marks = boundaries(lines, clips._recognize(pcm, 16000), len(pcm)/32000)
    (folder/"full.mp3").write_bytes(source.read_bytes())
    for i in range(len(lines)):
        subprocess.run(["ffmpeg","-v","error","-y","-i",str(source),"-ss",str(marks[i]),"-t",str(marks[i+1]-marks[i]),
                        "-codec:a","libmp3lame","-q:a","3",str(folder/f"{i}.mp3")],check=True)
    print(lesson["id"], "seconds", round(marks[-1],1), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("catalog", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        config.UPLOAD_DIR = Path(tmp)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda lesson: build(lesson,args.output), json.loads(args.catalog.read_text(encoding="utf-8"))))
