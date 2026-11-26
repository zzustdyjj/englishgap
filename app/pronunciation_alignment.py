"""Corroborate teaching-board candidates against the episode's original speech."""
import json
import os
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path
from tempfile import TemporaryDirectory

from . import config, materials


def analyze_audio(bvid, boards, saved_transcript=None):
    runtime = Path(os.getenv("PRONUNCIATION_STT_DIR", "/opt/englishgap/tools/pronunciation-stt"))
    script = Path(__file__).resolve().parents[1] / "scripts" / "pronunciation_stt.py"
    opening = max(0, min((b["sample_second"] for b in boards), default=0) - 2)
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
        if saved_transcript is None:
            subprocess.run([*command, str(script), str(wav), str(runtime / "base.bin"),
                            str(opening), str(out)], check=True,
                           timeout=max(300, materials.MAX_LINK_MINUTES * 120), env=env)
            saved_transcript = json.loads(out.read_text(encoding="utf-8"))
        times = [b["sample_second"] for b in boards]
        subprocess.run([*command, str(script.with_name("pronunciation_replays.py")),
                        str(wav), json.dumps(times), str(out)], check=True, timeout=240, env=env)
        return {**saved_transcript, "replays": json.loads(out.read_text(encoding="utf-8"))}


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
        # Try each plausible starting position. Comparing to a whole repeated
        # passage can otherwise join two separate replays into a false match.
        replay = transcript.get("replays", {}).get(str(board["sample_second"]))
        best = (0., False, 0, 0)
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
            corroborated = bool(replay and timestamps[lo]["start"] <= replay["original_second"]
                                < timestamps[hi-1]["end"])
            if (score, corroborated) > best[:2]:
                best = (score, corroborated, lo, hi)
        score, corroborated, lo, hi = best
        # Short generic fragments need exact evidence. Leave weak candidates
        # for review rather than speaking an invented or unrelated example.
        if len(tokens) < 2 or score < (1 if len(tokens) < 6 else .70):
            review.append({**board, "reason": "weak_opening_match", "match": round(score, 3)})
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
                         "replay_anchor": replay if corroborated else None})
    return accepted, review
