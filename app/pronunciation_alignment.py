"""Corroborate teaching-board candidates against the episode's original speech."""
import json
import os
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from tempfile import TemporaryDirectory

from . import config, materials


def analyze_audio(bvid):
    runtime = Path(os.getenv("PRONUNCIATION_STT_DIR", "/opt/englishgap/tools/pronunciation-stt"))
    script = Path(__file__).resolve().parents[1] / "scripts" / "pronunciation_stt.py"
    with TemporaryDirectory(prefix="pronunciation-asr-") as directory:
        wav = Path(directory) / "video.wav"
        out = Path(directory) / "asr.json"
        name, _ = materials._download_bilibili(bvid, 1)
        source = config.UPLOAD_DIR / name
        try:
            subprocess.run([config.FFMPEG, "-nostdin", "-v", "error", "-i", str(source),
                            "-ar", "16000", "-ac", "1", str(wav)], check=True, timeout=180)
        finally:
            source.unlink(missing_ok=True)
        command = ["nice", "-n", "12", str(runtime / "venv/bin/python")]
        env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        scan = subprocess.run([*command, str(script.with_name("pronunciation_audio_scan.py")), str(wav)],
                              check=True, capture_output=True, timeout=600, env=env)
        spans = json.loads(scan.stdout)
        if not spans:
            return {"repeat_spans": [], "segments": [], "opening_end": 0}
        subprocess.run([*command, str(script), str(wav), str(runtime / "base.bin"),
                        "26", str(out), "--reference"], check=True, timeout=600, env=env)
        return {**json.loads(out.read_text(encoding="utf-8")), "repeat_spans": spans}


def words(text):
    text = text.casefold().replace("’", "'")
    for short, full in (("wanna", "want to"), ("gonna", "going to")):
        text = re.sub(r"\b" + short + r"\b", full, text)
    return re.findall(r"[a-z]+(?:'[a-z]+)?|\d+", text)


def verify(boards, transcript):
    opening = [s for s in transcript["segments"] if s["end"] <= transcript["opening_end"]]
    reference = []
    timestamps = []
    for segment in opening:
        tokens = words(segment["text"])
        reference.extend(tokens)
        timestamps.extend([segment] * len(tokens))

    accepted, review = [], []
    for board in boards:
        text = board["text"]
        tokens = words(text)
        if board.get("uncertain_words"):
            review.append({**board, "reason": "uncertain_local_ocr"})
            continue
        # Try each plausible starting position. Comparing to a whole repeated
        # passage can otherwise join two separate replays into a false match.
        nearby = [r for r in transcript.get("repeat_spans", [])
                  if 0 <= board["sample_second"] - r["replay"] <= r["seconds"] + 16]
        best = (0., False, 0, 0)
        anchor = None
        for start, token in enumerate(reference):
            if token not in tokens[:4]:
                continue
            window = reference[start:start + len(tokens) + max(4, len(tokens)//3)]
            blocks = [b for b in SequenceMatcher(None, tokens, window, autojunk=False).get_matching_blocks() if b.size]
            if not blocks:
                continue
            lo, hi = blocks[0].b, blocks[-1].b + blocks[-1].size
            hits = sum(b.size for b in blocks)
            score = min(hits / len(tokens), hits / (hi - lo))
            lo, hi = start + lo, start + hi
            replay = next((r for r in nearby if timestamps[lo]["start"] < r["source"] + r["seconds"]
                           and timestamps[hi-1]["end"] > r["source"]), None)
            corroborated = replay is not None
            if (score, corroborated) > best[:2]:
                best = (score, corroborated, lo, hi)
                anchor = replay
        score, corroborated, lo, hi = best
        # Short generic fragments need exact evidence. Leave weak candidates
        # for review rather than speaking an invented or unrelated example.
        if len(tokens) < 2 or score < (1 if len(tokens) < 6 else .70):
            review.append({**board, "reason": "weak_opening_match", "match": round(score, 3)})
            continue
        # Closing recaps can repeat a board with a different underline or one OCR typo.
        if any(SequenceMatcher(None, tokens, words(prior["text"]), autojunk=False).ratio() >= .90
               and timestamps[lo]["start"] <= prior["source_segment_end"]
               and timestamps[hi-1]["end"] >= prior["source_segment_start"] for prior in accepted):
            continue
        matched = " " + " ".join(reference[lo:hi]) + " "
        def unlink(match):
            phrase = match[0].replace("-", " ")
            parts = words(phrase)
            if " " + " ".join(parts) + " " in matched:
                return phrase
            # A reduced function word may be mistranscribed inside a long
            # sequence of teaching marks. Keep the original board vocabulary.
            for index in range(1, len(parts)-1):
                if len(parts) >= 4 and parts[index] in {"and", "to", "a", "the"}:
                    left, right = " ".join(parts[:index]), " ".join(parts[index+1:])
                    if re.search(r" " + left + r" (?:\w+ )?" + right + r" ", matched):
                        return phrase
            return match[0]
        text = re.sub(r"\b[A-Za-z]+(?:-[A-Za-z]+)+\b", unlink, text)
        accepted.append({**board, "text": text, "match": round(score, 3),
                         "source_segment_start": timestamps[lo]["start"],
                         "source_segment_end": timestamps[hi-1]["end"],
                         "replay_anchor": anchor})
    return accepted, review
