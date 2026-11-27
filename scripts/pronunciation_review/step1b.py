"""Step 1 for user review: 10 new Lee episodes -> full source clip located by the audio skeleton.

Run on the server from a copy of the app code:  python step1.py <out dir>
Per episode: source.mp3 (the whole source), start.mp3 (3 s before -> 4 s after the source start),
end.mp3 (4 s before -> 3 s after the source end), ending.mp3 (the full replay at the end of the video).
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/tmp/step1-code/code")
from app import lee_pronunciation as L, materials  # noqa: E402

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
TESTED = set(range(974, 994))
PY = "/opt/englishgap/tools/pronunciation-stt/venv/bin/python"
SKELETON = "/tmp/step1-code/code/scripts/pronunciation_skeleton.py"
FF = ["ffmpeg", "-nostdin", "-v", "error", "-y"]

url = "https://api.bilibili.com/x/series/recArchivesByKeywords?mid=131058159&keywords=&orderby=pubdate&ps=30&pn="
items = []
for pn in (1, 2):
    try:
        data = L.authenticated_bili_data(url + str(pn)) or materials._bili_get(url + str(pn)).get("data") or {}
    except OSError as exc:  # B 站偶尔 412：已有的页够用就继续
        print("catalog page", pn, "failed:", exc, flush=True)
        break
    items += data.get("archives") or []
    if sum(1 for r in items if "练英语听力" in r["title"]) >= 30:
        break
    time.sleep(3)
eps = []
for row in sorted(items, key=lambda r: -r["pubdate"]):
    m = re.search(r"（(\d{3,4})）", row["title"])
    if m and int(m.group(1)) not in TESTED and "练英语听力" in row["title"]:
        eps.append({"ep": int(m.group(1)), "bvid": row["bvid"], "title": row["title"], "seconds": row.get("duration")})
    if len(eps) == 10:
        break
print("episodes:", [e["ep"] for e in eps], flush=True)

index = []
for e in eps:
    d = OUT / str(e["ep"])
    d.mkdir(exist_ok=True)
    t0 = time.time()
    try:
        view = L.authenticated_bili_data(f"https://api.bilibili.com/x/web-interface/view?bvid={e['bvid']}") or \
            materials._bili_get(f"https://api.bilibili.com/x/web-interface/view?bvid={e['bvid']}")["data"]
        play = f"https://api.bilibili.com/x/player/playurl?bvid={e['bvid']}&cid={view['cid']}"
        dash = (L.authenticated_bili_data(play + "&fnval=16&qn=80&fourk=1") or {}).get("dash") or \
            materials._bili_get(play + "&fnval=16")["data"]["dash"]
        stream = max(dash["audio"], key=lambda s: s["bandwidth"])
        for u in L.stream_urls(stream):
            try:
                (d / "audio").write_bytes(materials._bili_get(u, raw=True))
                break
            except OSError:
                continue
        subprocess.run([*FF, "-i", str(d / "audio"), "-ar", "16000", "-ac", "1", str(d / "mono.wav")], check=True)
        subprocess.run(["nice", "-n", "10", PY, SKELETON, str(d / "mono.wav"), str(d / "skeleton")], check=True,
                       stdout=subprocess.DEVNULL)
        sk = json.loads((d / "skeleton" / "skeleton.json").read_text())
        src = sk["source"]
        row = {**e, "duration": sk["duration"], "found": src.get("found", False), "seconds_taken": round(time.time() - t0, 1)}
        if src.get("found"):
            s0, s1 = src["source"]
            e0, e1 = src["ending_replay"]
            row.update(source=[s0, s1], length=src["length"], ending=[e0, e1], similarity=src.get("source_sim"),
                       candidates=src.get("candidates"), checks=src.get("checks"), problems=src.get("problems"))

            def cut(name, a, b):
                a = max(0.0, a)
                subprocess.run([*FF, "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(d / "audio"), "-ac", "1",
                                "-b:a", "40k", str(d / f"{name}.mp3")], check=True)
            cut("source", s0, s1)
            cut("start", s0 - 3, s0 + 4)
            cut("end", s1 - 4, s1 + 3)
            cut("ending", e0, e1)
        index.append(row)
    except Exception as exc:  # noqa: BLE001
        index.append({**e, "error": f"{type(exc).__name__}: {exc}"})
    print(json.dumps(index[-1], ensure_ascii=False), flush=True)
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
