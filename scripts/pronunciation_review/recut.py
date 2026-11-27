import json, subprocess
from pathlib import Path
OUT = Path("/tmp/step1-out")
idx = json.loads((OUT / "index.json").read_text())
FF = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
for row in idx:
    d = OUT / str(row["ep"])
    src = json.loads((d / "skeleton" / "skeleton.json").read_text())["source"]
    s0, s1 = src["source"]; e0, e1 = src["ending_replay"]
    row.update(source=[s0, s1], length=src["length"], ending=[e0, e1], similarity=src.get("source_sim"),
               checks=src["checks"], problems=src["problems"], candidates=src.get("candidates"))
    def cut(name, a, b):
        a = max(0.0, a)
        subprocess.run([*FF, "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(d / "audio"), "-ac", "1", "-b:a", "40k", str(d / f"{name}.mp3")], check=True)
    cut("source", s0, s1); cut("start", s0 - 3, s0 + 4); cut("end", s1 - 4, s1 + 3); cut("ending", e0, e1)
(OUT / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=1))
print("ok")
