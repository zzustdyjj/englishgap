"""Step 2a: transcribe each episode's whole audio with Aliyun fun-asr (realtime, word/character times).

Usage (server, app code copy on sys.path):  python step2_asr.py /tmp/step1-out /tmp/step1-out2
Writes <ep>/transcript.json: [{"t": text, "b": start s, "e": end s, "p": punctuation}, ...]
"""
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, "/tmp/step1-code/code")
from app import clips  # noqa: E402

for root in map(Path, sys.argv[1:]):
    for d in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True):
        out = d / "transcript.json"
        if out.exists():
            continue
        with wave.open(str(d / "mono.wav")) as w:
            pcm, rate = w.readframes(w.getnframes()), w.getframerate()
        t = time.time()
        try:
            words = asyncio.run(asyncio.wait_for(clips._recognize_ws(pcm, rate), 900))
        except Exception as exc:  # noqa: BLE001
            print(d.name, "FAILED", type(exc).__name__, str(exc)[:200], flush=True)
            continue
        out.write_text(json.dumps(words, ensure_ascii=False))
        latin = sum(1 for w in words if w["t"][:1].isascii())
        print(d.name, "audio", round(len(pcm) / 2 / rate), "s -> words", len(words), "english", latin,
              "took", round(time.time() - t, 1), "s", flush=True)
