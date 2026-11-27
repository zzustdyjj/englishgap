"""声音骨架：找出 Lee 视频里「完整原素材」和每一次重放，不看画面、不调模型。

思路（2026-11-27 和用户商定）：
1. 片头、片尾各完整放一遍原素材。从开头取几段几秒的声音，到视频后半找它们再次出现的位置，
   得到片头 → 片尾的时间差 L；再沿这个时间差逐帧比对，向前向后扩到对不上为止，就是原素材的起止和长度。
2. 中间部分用 2 秒的窗口一点点往后探，每个窗口在原素材里找最像的位置。时间差一致、分数够高的相邻窗口
   连成一段重放（A、A+B……）；对不上的是老师讲解、或者插播的其他素材。
3. 每段重放结束后 0–8 秒每秒截一张小图，看板书是第几秒出来的。

特征：16 kHz 单声道 → 25 ms 窗、10 ms 步长 → 40 个梅尔频带的对数能量 → 每个频带全片去均值除方差 → 每帧归一化。
两段声音的相似度＝对齐后逐帧余弦相似度的平均（用 FFT 一次算出所有时间差）。

用法：python pronunciation_skeleton.py <音频（或带声音的视频）> <输出目录> [--video <视频文件>]
B 站的 DASH 流音视频分开：声音用 audio，截图用 --video 指定的画面文件。
输出：<输出目录>/skeleton.json；带 --frames 时还截 replay-<n>-<秒>.jpg
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

SR, WIN, HOP, NFFT, BANDS = 16000, 400, 160, 512, 40
FPS = SR // HOP  # 每秒 100 帧（10 ms）


def load(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def mel_filters() -> np.ndarray:
    def mel(f): return 2595 * np.log10(1 + f / 700)
    def hz(m): return 700 * (10 ** (m / 2595) - 1)
    pts = hz(np.linspace(mel(100), mel(7600), BANDS + 2))
    bins = np.floor((NFFT + 1) * pts / SR).astype(int)
    fb = np.zeros((BANDS, NFFT // 2 + 1), np.float32)
    for b in range(BANDS):
        lo, mid, hi = bins[b], bins[b + 1], bins[b + 2]
        fb[b, lo:mid] = (np.arange(lo, mid) - lo) / max(mid - lo, 1)
        fb[b, mid:hi] = (hi - np.arange(mid, hi)) / max(hi - mid, 1)
    return fb


def features(x: np.ndarray) -> np.ndarray:
    n = 1 + (len(x) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(WIN).astype(np.float32)
    power = np.abs(np.fft.rfft(frames, NFFT)) ** 2
    f = np.log(power @ mel_filters().T + 1e-6)
    f = (f - f.mean(0)) / (f.std(0) + 1e-6)
    return f / (np.linalg.norm(f, axis=1, keepdims=True) + 1e-6)


def match_scores(hay: np.ndarray, needle: np.ndarray) -> np.ndarray:
    """needle 放在 hay 每个位置上的平均逐帧余弦相似度（位置 0..len(hay)-len(needle)）。"""
    m, n = len(hay), len(needle)
    size = 1 << int(np.ceil(np.log2(m + n)))
    H = np.fft.rfft(hay, size, axis=0)
    N = np.fft.rfft(needle[::-1], size, axis=0)
    full = np.fft.irfft(H * N, size, axis=0).sum(1)
    return full[n - 1:m] / n


def run_sim(f: np.ndarray, a: int, b: int, length: int) -> np.ndarray:
    """从 a、b 起逐帧余弦相似度，1 秒滑动平均。"""
    length = min(length, len(f) - a, len(f) - b)
    s = (f[a:a + length] * f[b:b + length]).sum(1)
    k = np.ones(FPS) / FPS
    return np.convolve(s, k, mode="same")


def peaks(sc: np.ndarray, thr: float, gap: int) -> list[int]:
    """分数高于 thr 的局部最高点（相距至少 gap 帧）。"""
    out = []
    for k in np.argsort(sc)[::-1]:
        if sc[k] < thr:
            break
        if all(abs(k - j) >= gap for j in out):
            out.append(int(k))
        if len(out) >= 8:
            break
    return out


def extent(sim: np.ndarray, anchor: int, thr=0.45) -> tuple[int, int]:
    lo = hi = anchor
    while lo > 0 and sim[lo - 1] >= thr:
        lo -= 1
    while hi < len(sim) - 1 and sim[hi + 1] >= thr:
        hi += 1
    return lo, hi


def find_source(f: np.ndarray, dur: float) -> dict:
    """片头那遍完整原素材 → 片尾在哪里又完整放了一遍。
    开头几段声音在后半段可能出现好几次（中间的 A+B 重放、片尾完整回放）。每个出现的位置都沿时间差往两边扩，
    能连续对上最长的那个就是片尾完整回放；一样长取更靠后的。"""
    probes, cands = [], {}
    start = int(len(f) * 0.4)  # 片尾那遍在后半段
    for t0 in (3, 8, 13, 18, 25):
        a = t0 * FPS
        needle = f[a:a + 5 * FPS]
        if len(needle) < 5 * FPS:
            continue
        sc = match_scores(f[start:], needle)
        for k in peaks(sc, 0.75, 3 * FPS):
            L = start + k - a
            probes.append({"probe": t0, "lag": round(L / FPS, 2), "score": round(float(sc[k]), 3)})
            if any(abs(L - c) <= 10 for c in cands):
                continue
            sim = run_sim(f, 0, L, len(f) - L)
            lo, hi = extent(sim, a + 2 * FPS)
            cands[L] = (lo, hi, float(sim[lo:hi].mean()) if hi > lo else 0)
    if not cands:
        return {"found": False, "probes": probes}
    # 片尾：原素材带字幕完整放一遍（偶尔剪辑失误放两遍），后面只剩几秒总结页和主讲人的一句结束语。
    # 所以取「几乎完整」（至少最长那处的 85%）的匹配里最靠后的一处。不能只取最长的：原素材后面紧接着的
    # 东西如果和它相似（第 974 期），匹配会多延伸一截，反而比真正的完整回放还长。
    longest = max(v[1] - v[0] for v in cands.values())
    full = {k: v for k, v in cands.items() if v[1] - v[0] >= 0.85 * longest}
    L = max(full)
    lo, hi, m = full[L]
    s0, s1, e0, e1 = lo / FPS, hi / FPS, (lo + L) / FPS, (hi + L) / FPS
    checks = {
        "tail_after_ending": round(dur - e1, 2),          # 片尾完整回放之后只该剩几秒结束语
        "source_starts_at": round(s0, 2),                 # 原素材该从视频开头不远处开始
        "length": round(s1 - s0, 2),
        "full_plays_at_end": len(full),                   # 片尾完整放了几遍（正常 1 遍）
    }
    problems = []
    if checks["tail_after_ending"] > 15:
        problems.append("片尾完整回放之后还有很长一段：可能没找到真正的最后一遍")
    if checks["source_starts_at"] > 20:
        problems.append("原素材开始得太晚：开头可能不是原素材")
    if not 8 <= checks["length"] <= 90:
        problems.append("原素材长度不合常理")
    return {"found": True, "lag": round(L / FPS, 3), "probes": probes,
            "candidates": [{"lag": round(k / FPS, 2), "covers": round((v[1] - v[0]) / FPS, 2)} for k, v in sorted(cands.items())],
            "source": [round(s0, 2), round(s1, 2)], "length": round(s1 - s0, 2),
            "ending_replay": [round(e0, 2), round(e1, 2)], "source_sim": round(m, 3),
            "checks": checks, "problems": problems}


def groups(replays: list[dict], strong=0.85) -> list[dict]:
    """连着放的几段重放（A+B：先放上一段、紧接着放新的一段）合成一组；一组里至少有一段是强匹配。
    组结束后 1 秒左右就是这一组新讲的板书（2026-11-27 七期实测）。"""
    out, cur = [], None
    for r in sorted(replays, key=lambda r: r["video"][0]):
        if cur and r["video"][0] - cur["video"][1] <= 3.0:
            cur["video"][1] = max(cur["video"][1], r["video"][1])
            cur["parts"].append(r)
            continue
        if cur:
            out.append(cur)
        cur = {"video": list(r["video"]), "parts": [r]}
    if cur:
        out.append(cur)
    keep = []
    for g in out:
        if not any(p["score"] >= strong and p["seconds"] >= 4 for p in g["parts"]):
            continue  # 只有零星的弱匹配：多半是老师讲解时念到原句，不是重放
        last = max(g["parts"], key=lambda p: p["video"][1])
        keep.append({"video": [round(g["video"][0], 2), round(g["video"][1], 2)],
                     "source": [round(min(p["source"][0] for p in g["parts"]), 2), round(last["source"][1], 2)],
                     "new_source": list(last["source"]), "board_at": round(g["video"][1] + 1, 2), "parts": len(g["parts"])})
    return keep


def scan_middle(f: np.ndarray, src: tuple[int, int], mid: tuple[int, int], win=2.0, step=0.25, thr=0.55) -> tuple[list, list]:
    """中间部分逐窗在原素材里找位置，再把时间差一致的相邻窗口连成一段重放。"""
    s0, s1 = src
    source = f[s0:s1]
    W, S = int(win * FPS), int(step * FPS)
    rows = []
    for a in range(mid[0], mid[1] - W, S):
        sc = match_scores(source, f[a:a + W])
        k = int(sc.argmax())
        rows.append((a, s0 + k, float(sc[k])))
    segs, cur = [], None
    for a, pos, score in rows:
        lag = a - pos
        if score >= thr and cur and abs(lag - cur["lag"]) <= 5 and a - cur["last"] <= W:
            cur["last"], cur["n"], cur["sum"] = a, cur["n"] + 1, cur["sum"] + score
            continue
        if cur and cur["n"] >= 2:
            segs.append(cur)
        cur = {"lag": lag, "first": a, "last": a, "n": 1, "sum": score} if score >= thr else None
    if cur and cur["n"] >= 2:
        segs.append(cur)
    out = []
    for g in segs:
        L = g["lag"]  # 视频位置 − 原素材位置
        # 边界细化：沿这个时间差逐帧比（1 秒平均），从窗口首尾向外扩到相似度掉到 0.45 以下；不超出原素材的范围
        v_lo = max(g["first"] - 5 * FPS, s0 + L, 0)
        v_hi = min(g["last"] + W + 5 * FPS, s1 + L, len(f))
        sim = run_sim(f, v_lo - L, v_lo, v_hi - v_lo)
        a, b = g["first"] - v_lo, min(g["last"] + W, v_hi) - v_lo - 1
        while a > 0 and sim[a - 1] >= 0.45:
            a -= 1
        while b < len(sim) - 1 and sim[b + 1] >= 0.45:
            b += 1
        v0, v1 = v_lo + a, v_lo + b + 1
        out.append({"video": [round(v0 / FPS, 2), round(v1 / FPS, 2)], "source": [round((v0 - L) / FPS, 2), round((v1 - L) / FPS, 2)],
                    "seconds": round((v1 - v0) / FPS, 2), "score": round(g["sum"] / g["n"], 3), "windows": g["n"]})
    return out, [(round(a / FPS, 2), round(pos / FPS, 2), round(s, 3)) for a, pos, s in rows]


def grab(video: Path, t: float, out: Path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=360:-2",
                    "-q:v", "5", str(out)], check=False)


def main():
    media, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    video = Path(sys.argv[sys.argv.index("--video") + 1]) if "--video" in sys.argv else None
    outdir.mkdir(parents=True, exist_ok=True)
    x = load(media)
    dur = len(x) / SR
    f = features(x)
    src = find_source(f, dur)
    result = {"file": str(media), "duration": round(dur, 2), "source": src}
    if src.get("found"):
        s0, s1 = int(src["source"][0] * FPS), int(src["source"][1] * FPS)
        e0 = int(src["ending_replay"][0] * FPS)
        replays, rows = scan_middle(f, (s0, s1), (s1, e0))
        result["replays"] = replays
        gs = groups(replays)
        # 最后一组紧挨着片尾完整回放（「再完整听一遍」的引子），后面没有新板书
        ending0 = src["ending_replay"][0]
        for g in gs:
            g["board"] = ending0 - g["video"][1] > 2.0
        result["groups"] = gs
        result["boards_at"] = [g["board_at"] for g in gs if g["board"]]
        (outdir / "windows.json").write_text(json.dumps(rows), encoding="utf-8")
        if video:
            for n, g in enumerate(result["groups"], 1):
                for d in range(0, 9):
                    grab(video, g["video"][1] + d, outdir / f"group-{n}-{d}.jpg")
            grab(video, src["source"][1] + 1, outdir / "after-source.jpg")
            grab(video, src["ending_replay"][0] + 3, outdir / "ending.jpg")
    (outdir / "skeleton.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
