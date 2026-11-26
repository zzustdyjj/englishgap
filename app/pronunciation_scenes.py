"""Read the original English passage on each distinct teaching board."""
from pathlib import Path
import io
import os
from difflib import SequenceMatcher
from functools import lru_cache
import re
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageFilter

from . import config, materials


def _ink(frame):
    # Ignore the corner watermark and player footer. Compare bright lettering
    # against its local background so the board itself can be any colour.
    with Image.open(frame) as im:
        gray = im.convert("L").resize((256, 144)).crop((8, 12, 248, 134))
    return ImageChops.subtract(gray, gray.filter(ImageFilter.GaussianBlur(2))).point(
        lambda value: 255 if value > 20 else 0)


def _similar(a, b):
    shared = ImageChops.darker(a, b).histogram()[255]
    total = a.histogram()[255] + b.histogram()[255]
    return total >= 140 and 2 * shared / total >= .72


def board_candidates(frames):
    # A teaching board stays visible while the teacher explains it. A moving
    # underline changes only a small part of its lettering.
    previous = last_board = None
    selected = []
    for frame in frames:
        ink = _ink(frame)
        if previous is not None and _similar(previous, ink):
            if last_board is None or not _similar(last_board, ink):
                selected.append(frame)
                last_board = ink
        previous = ink
    return selected


@lru_cache(maxsize=1)
def english_words():
    dictionary = Path("/usr/share/pocketsphinx/model/en-us/cmudict-en-us.dict")
    if not dictionary.exists():
        return set()
    return {line.partition(" ")[0].lower() for line in dictionary.read_text().splitlines() if line}


def read_candidates(frames, transcript):
    """Read stable frames around independent acoustic matches, using local English OCR."""
    spans = transcript["repeat_spans"]
    reference = " ".join(s["text"] for s in transcript["segments"] if s["end"] <= transcript["opening_end"])
    vocabulary = set(re.findall(r"[a-z]+", reference.lower())) | {"wanna", "gonna", "uh", "um"}
    ref_words = re.findall(r"[a-z]+", reference.lower())
    dictionary = english_words()
    found = []
    seen = set()
    for frame in frames:
        second = (int(frame.stem) - 1) * 2
        if not any(0 <= second - span[side] <= span["seconds"] + 16
                   for span in spans for side in ("replay", "source")):
            continue
        with Image.open(frame) as image:
            w, h = image.size
            region = image.convert("L").crop((int(.012*w), int(.1*h), int(.988*w), int(.94*h)))
            region = region.resize((region.width*2, region.height*2))
            # Extract the pale chalk strokes, ignoring the board colour and watermark.
            binary = region.point(lambda value: 0 if value > 155 else 255)
            data = io.BytesIO()
            binary.save(data, format="PNG")
        read = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6"],
                              input=data.getvalue(), capture_output=True, check=True, timeout=30,
                              env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        lines = []
        for line in read.stdout.decode().splitlines():
            line = line.replace("’", "'").replace("“", '"').replace("”", '"')
            line = re.sub(r"(?<!\S)\|(?!\S)", "I", line)
            line = re.sub(r"(?<=[a-zA-Z])\s*-\s*(?=[a-zA-Z])", " ", line)
            tokens = re.findall(r"[a-zA-ZÀ-ÿ]+", line)
            if not tokens:
                continue
            def repair(index, word):
                low = word.lower()
                if low in vocabulary or low in dictionary or len(low) < 3:
                    return word
                nearby = {}
                for i, ref in enumerate(ref_words):
                    left = index > 0 and i > 0 and ref_words[i-1] == tokens[index-1].lower()
                    right = (index+1 < len(tokens) and i+1 < len(ref_words)
                             and ref_words[i+1] == tokens[index+1].lower())
                    if left or right:
                        similarity = SequenceMatcher(None, low, ref).ratio()
                        if similarity >= .66:
                            nearby[ref] = max(nearby.get(ref, 0), similarity + .15 * (left and right))
                choices = sorted(nearby, key=nearby.get, reverse=True)
                if choices and (len(choices) == 1 or nearby[choices[0]] - nearby[choices[1]] >= .12):
                    return choices[0].capitalize() if word[0].isupper() else choices[0]
                return word
            repaired = [repair(i, word) for i, word in enumerate(tokens)]
            if sum(w.lower() in vocabulary for w in repaired) / len(tokens) < .58:
                if lines:
                    break
                continue
            replacements = iter(repaired)
            lines.append(re.sub(r"[a-zA-ZÀ-ÿ]+", lambda m: next(replacements), line.strip()))
        text = " ".join(lines).replace('"\'', '"')
        key = tuple(re.findall(r"[a-z]+", text.lower()))
        if key and key not in seen:
            seen.add(key)
            uncertain = [word for word in key if word not in vocabulary and
                         (len(word) > 2 and dictionary and word not in dictionary)]
            found.append({"text":text, "sample_second":second, "uncertain_words": uncertain})
    return found


def extract(bvid, transcript):
    if not transcript["repeat_spans"]:
        return []
    view = materials._bili_get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}")["data"]
    if not 0 < view["duration"] <= materials.MAX_LINK_MINUTES * 60:
        raise ValueError("Unsupported pronunciation video duration")
    play = materials._bili_get(f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={view['cid']}&fnval=16")
    streams = play["data"]["dash"]["video"]
    stream = min(streams, key=lambda v: (abs(v["height"]-720), v.get("bandwidth",0)))
    with TemporaryDirectory(prefix="pronunciation-scenes-") as work:
        root = Path(work)
        video = root / "source.mp4"
        video.write_bytes(materials._bili_get(stream.get("baseUrl") or stream["base_url"], raw=True))
        subprocess.run([config.FFMPEG, "-v", "error", "-i", str(video), "-vf",
                        "fps=1/2:start_time=0,scale='min(iw,1280)':-2", "-threads", "1",
                        "-q:v", "3", str(root/"%05d.jpg")], check=True, timeout=240)
        frames = sorted(root.glob("*.jpg"))
        if not frames:
            raise ValueError("No video frames decoded")
        return read_candidates(board_candidates(frames), transcript)
