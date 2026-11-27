"""Step 2b: lay out each episode from its transcript + audio skeleton, and find the board windows.

For each episode folder (from step 1, with transcript.json and skeleton/skeleton.json):
- source words: English words inside the full source clip
- text replays: runs of >= 3 source words recurring in order elsewhere (cross-check with the audio replays)
- replay groups: replays (audio or text) less than 3 s apart
- board windows: from the end of one group to the start of the next one (or the ending replay);
  inside a window: teacher talk (Chinese), teacher quoting the source (English that matches), other English (inserted clips)
- frames: one 1080p/720p video download per episode, a frame at window start + 1.5 s, middle, end - 1 s
Writes <ep>/layout.json and <ep>/win-<n>-<a|b|c>.jpg
"""
import json
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, "/tmp/step1-code/code")
from app import lee_pronunciation as L, materials  # noqa: E402

FF = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
norm = lambda w: re.sub(r"[^a-z0-9']", "", w.lower().replace("’", "'"))  # noqa: E731
is_en = lambda w: bool(re.search(r"[A-Za-z]", w["t"]))  # noqa: E731
is_zh = lambda w: bool(re.search(r"[一-鿿]", w["t"]))  # noqa: E731


def text_replays(words, s0, s1, e0):
    src = [w for w in words if is_en(w) and s0 - 0.3 <= w["b"] <= s1 + 0.3 and norm(w["t"])]
    other = [w for w in words if is_en(w) and w["b"] > s1 + 0.3 and w["e"] < e0 - 0.3 and norm(w["t"])]
    if not src or not other:
        return src, [], other
    sm = SequenceMatcher(None, [norm(w["t"]) for w in src], [norm(w["t"]) for w in other], autojunk=False)
    blocks = []
    # 一段原句可能被重放好几次：反复找最长的连续对上，用过的视频词不再用
    used = set()
    a_seq, b_seq = [norm(w["t"]) for w in src], [norm(w["t"]) for w in other]
    while True:
        best = None
        for i in range(len(b_seq)):
            if i in used:
                continue
            for j in range(len(a_seq)):
                k = 0
                while i + k < len(b_seq) and j + k < len(a_seq) and i + k not in used and b_seq[i + k] == a_seq[j + k]:
                    k += 1
                if k >= 3 and (best is None or k > best[2]):
                    best = (i, j, k)
        if not best:
            break
        i, j, k = best
        used.update(range(i, i + k))
        blocks.append({"video": [other[i]["b"], other[i + k - 1]["e"]], "source": [src[j]["b"], src[j + k - 1]["e"]],
                       "words": k, "text": " ".join(w["t"] for w in other[i:i + k])})
    blocks.sort(key=lambda b: b["video"][0])
    matched = set(used)
    loose = [w for n, w in enumerate(other) if n not in matched]
    return src, blocks, loose


def main(folder: Path):
    sk = json.loads((folder / "skeleton" / "skeleton.json").read_text())
    src = sk["source"]
    s0, s1 = src["source"]
    e0, e1 = src["ending_replay"]
    words = json.loads((folder / "transcript.json").read_text())
    src_words, blocks, loose = text_replays(words, s0, s1, e0)
    # 重放：声音找到的（4 秒以上）+ 文字找到的（3 个词以上），合在一起按时间排
    replays = [{"video": r["video"], "source": r["source"], "by": "audio", "score": r["score"]}
               for r in sk.get("replays") or [] if r["seconds"] >= 4]
    for b in blocks:
        hit = next((r for r in replays if r["video"][0] - 1 <= b["video"][0] and b["video"][1] <= r["video"][1] + 1), None)
        if hit:
            hit["by"] = "audio+text"
            hit.setdefault("text", []).append(b["text"])
        else:
            replays.append({"video": [round(b["video"][0], 2), round(b["video"][1], 2)], "source": b["source"], "by": "text",
                            "text": [b["text"]]})
    replays.sort(key=lambda r: r["video"][0])
    groups = []
    for r in replays:
        if groups and r["video"][0] - groups[-1]["video"][1] <= 3.0:
            groups[-1]["video"][1] = max(groups[-1]["video"][1], r["video"][1])
            groups[-1]["parts"].append(r)
        else:
            groups.append({"video": list(r["video"]), "parts": [r]})
    # 板书之间的分界：声音确认的原素材重放（原声真的在放），6 秒以上（A、A+B、B+C）。
    # 只有文字对上、声音对不上的，是老师用自己的声音念板书上的句子：留在板书窗口里，用来看这块板书讲的是哪几句。
    big = [g for g in groups if any("audio" in p["by"] for p in g["parts"])
           and max(p["video"][1] for p in g["parts"] if "audio" in p["by"]) - min(p["video"][0] for p in g["parts"] if "audio" in p["by"]) >= 6]
    windows = []
    bounds = [g["video"] for g in big] + [[e0, e1]]
    for n, g in enumerate(big):
        a, b = g["video"][1], bounds[n + 1][0]
        if b - a < 3:
            continue
        inside = [w for w in words if a <= w["b"] < b]
        zh = [w for w in inside if is_zh(w)]
        en = [w for w in inside if is_en(w)]
        quotes = [w for w in en if any(norm(w["t"]) == norm(s["t"]) for s in src_words)]
        snippets = [{"video": [round(x, 2) for x in r["video"]], "text": (r.get("text") or [""])[0], "by": r["by"]}
                    for r in replays if a - 0.5 <= r["video"][0] and r["video"][1] <= b + 0.5]
        # 讲到原素材的哪里：组里放到原素材最远的地方
        reach = max(p["source"][1] for p in g["parts"])
        windows.append({"start": round(a, 2), "end": round(b, 2), "after_group": [round(x, 2) for x in g["video"]],
                        "reach": round(reach, 2), "zh_chars": len(zh), "en_words": len(en), "quoted_source_words": len(quotes),
                        "snippets": snippets, "lead_in": b - a < 3 or n == len(big) - 1 and e0 - g["video"][1] < 3,
                        "teacher": "".join(w["t"] + w["p"] for w in inside)[:400]})
    layout = {"source": [s0, s1], "ending": [e0, e1], "duration": sk["duration"],
              "source_text": [[w["t"], round(w["b"], 2), round(w["e"], 2)] for w in src_words],
              "replays": replays, "groups": [{"video": g["video"], "parts": len(g["parts"])} for g in groups], "windows": windows}
    (folder / "layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=1))
    return layout


def frames(folder: Path, layout, bvid):
    video = folder / "video"
    if not video.exists():
        view = L.authenticated_bili_data(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}") or \
            materials._bili_get(f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}")["data"]
        play = f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={view['cid']}"
        dash = (L.authenticated_bili_data(play + "&fnval=16&qn=80&fourk=1") or {}).get("dash") or {}
        for height, url in L.board_sources(dash, play):
            try:
                video.write_bytes(materials._bili_get(url, raw=True))
                break
            except OSError:
                continue
    for n, w in enumerate(layout["windows"]):
        # 每 6 秒一帧：窗口里板书换没换、有没有插别的画面，一眼能看出来
        ts, t = [], w["start"] + 1.5
        while t < w["end"] - 0.5 and len(ts) < 14:
            ts.append(round(t, 1)); t += 6
        w["frames"] = ts
        for k, t in enumerate(ts):
            subprocess.run([*FF, "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "6",
                            str(folder / f"win-{n}-{k}.jpg")], check=False)
    (folder / "layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    for root in map(Path, sys.argv[1:]):
        idx = {r["ep"]: r for r in json.loads((root / "index.json").read_text())}
        for d in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name, reverse=True):
            if not (d / "transcript.json").exists():
                print(d.name, "no transcript", flush=True)
                continue
            lay = main(d)
            frames(d, lay, idx[int(d.name)]["bvid"])
            print(d.name, "replays", len(lay["replays"]), "(text-only", sum(r["by"] == "text" for r in lay["replays"]), ")",
                  "windows", [(w["start"], w["end"], w["zh_chars"], w["quoted_source_words"]) for w in lay["windows"]], flush=True)
