"""Step 6+7 trial on one or two episodes: read the picked board frame, then time each board word.

Method A (new): find the board words in the Aliyun transcript of the opening source, take its times.
Method B (old): PocketSphinx forced alignment of the board text against the segment's source audio.
Also: the ending replay is the same audio transcribed a second time; shifted onto the opening, it is an
independent second reading of the times.

Usage (server): python step7_try.py picks.json /tmp/step7   (episode folders in /tmp/step1-out*, found by name)
Writes /tmp/step7/<ep>/: board-<stage>.png/.json, result.json, clips/*.mp3
"""
import json
import re
import statistics
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, "/tmp/step1-code/code")
from app import lee_pronunciation as L  # noqa: E402

FF = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
ALIGN_PY = "/opt/englishgap/tools/pronunciation-align-v1/bin/python"
ALIGN = "/tmp/step1-code/code/scripts/pronunciation_word_align.py"
WORD = L.WORD


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen " \
       "seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def say_number(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else ONES[n % 10])
    if 1100 <= n <= 2099 and n % 100:  # years: 1999 -> nineteen ninety nine, 2012 -> twenty twelve
        return say_number(n // 100) + say_number(n % 100)
    if n < 1000:
        return ONES[n // 100] + "hundred" + ("" if n % 100 == 0 else say_number(n % 100))
    return str(n)


def norm(w):
    w = re.sub(r"[^a-z0-9]", "", w.lower().replace("’", "'"))
    return say_number(int(w)) if w.isdigit() and len(w) <= 4 else w


def english(words, a, b):
    return [w for w in words if re.search(r"[A-Za-z0-9]", w["t"]) and a <= (w["b"] + w["e"]) / 2 <= b and norm(w["t"])]


def match(board, heard):
    """board: list of words; heard: [{"t","b","e"}]. Returns per board word [b, e] or None, and how each was found."""
    A, B = [norm(w) for w in board], [norm(w["t"]) for w in heard]
    times, how = [None] * len(A), [None] * len(A)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = [heard[j1 + k]["b"], heard[j1 + k]["e"]]
                how[i1 + k] = "same"
        elif op == "replace":
            # 写法不同、字母一样：housemaid ↔ house maid、immerse ↔ immer se、live-in ↔ livein。
            # 从左往右，一个板书词拼 1–3 个转写词，或 1–3 个板书词拼一个转写词，拼出来一样就认
            i, j = i1, j1
            while i < i2 and j < j2:
                hit = None
                for n in (1, 2, 3):
                    if j + n <= j2 and A[i] == "".join(B[j:j + n]):
                        hit = (1, n)
                        break
                    if i + n <= i2 and "".join(A[i:i + n]) == B[j]:
                        hit = (n, 1)
                        break
                if not hit:
                    # 板书多出来或转写听错的词：先跳过板书这一边，再试跳过转写那一边
                    ahead = next((n for n in range(1, 4) if j + n < j2 and A[i] == B[j + n]), None)
                    if ahead:
                        j += ahead
                    else:
                        i += 1
                    continue
                na, nb = hit
                b0, b1 = heard[j]["b"], heard[j + nb - 1]["e"]
                for x in range(na):  # 几个板书词拼一个转写词：按字母数分时间
                    total = sum(len(A[i + y]) for y in range(na)) or 1
                    before = sum(len(A[i + y]) for y in range(x))
                    times[i + x] = [round(b0 + (b1 - b0) * before / total, 3),
                                    round(b0 + (b1 - b0) * (before + len(A[i + x])) / total, 3)]
                    how[i + x] = "spelling"
                i, j = i + na, j + nb
    # 没找到的：放进左右邻居之间的空当，按字母数分
    k = 0
    while k < len(A):
        if times[k]:
            k += 1
            continue
        j = k
        while j < len(A) and not times[j]:
            j += 1
        left = times[k - 1][1] if k else (times[j][0] - 0.3 * (j - k) if j < len(A) else None)
        right = times[j][0] if j < len(A) else (left + 0.3 * (j - k) if left is not None else None)
        if left is not None and right is not None and right > left:
            total = sum(max(1, len(A[x])) for x in range(k, j))
            t = left
            for x in range(k, j):
                d = (right - left) * max(1, len(A[x])) / total
                times[x] = [round(t, 3), round(t + d, 3)]
                how[x] = "filled"
                t += d
        elif left is not None and right is not None:
            # 没有空当（板书写了两遍 I、转写只听到一个）：和右边（没有就左边）那个词平分它的时间
            nb = j if j < len(A) else k - 1
            b0, b1 = times[nb]
            parts = j - k + 1
            seq = list(range(k, j)) + [nb] if nb == j else [nb] + list(range(k, j))
            for n, x in enumerate(seq):
                times[x] = [round(b0 + (b1 - b0) * n / parts, 3), round(b0 + (b1 - b0) * (n + 1) / parts, 3)]
                how[x] = "shared" if x != nb else how[x]
        k = j
    return times, how


def lag_of(words, s0, s1, e0, e1):
    """Seconds from the opening source to the ending replay, from words heard in both."""
    a, b = english(words, s0, s1), english(words, e0, e1)
    sm = SequenceMatcher(None, [norm(w["t"]) for w in a], [norm(w["t"]) for w in b], autojunk=False)
    d = [b[m.b + k]["b"] - a[m.a + k]["b"] for m in sm.get_matching_blocks() for k in range(m.size)]
    return statistics.median(d) if d else None, b


def cut(audio, start, end, out):
    subprocess.run([*FF, "-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(audio), "-ac", "1",
                    "-c:a", "libmp3lame", "-q:a", "4", str(out)], check=True)


def run(ep, segs, out):
    d = next(p for p in (Path(f"/tmp/step1-out/{ep}"), Path(f"/tmp/step1-out2/{ep}")) if p.exists())
    out.mkdir(parents=True, exist_ok=True)
    (out / "clips").mkdir(exist_ok=True)
    sk = json.loads((d / "skeleton" / "skeleton.json").read_text())
    s0, s1 = sk["source"]["source"]
    e0, e1 = sk["source"]["ending_replay"]
    words = json.loads((d / "transcript.json").read_text())
    lag, ending_words = lag_of(words, s0, s1, e0, e1)
    src16 = out / "source16.wav"
    subprocess.run([*FF, "-ss", f"{s0:.3f}", "-t", f"{s1 - s0:.3f}", "-i", str(d / "audio"), "-ac", "1", "-ar", "16000",
                    str(src16)], check=True)
    boards = []
    for seg in segs:
        png = out / f"board-{seg['stage']}.png"
        if not png.exists():
            subprocess.run([*FF, "-ss", f"{seg['picked']:.3f}", "-i", str(d / "video"), "-frames:v", "1", str(png)], check=True)
        cache = out / f"board-{seg['stage']}.json"
        if not cache.exists():
            cache.write_text(json.dumps(L.recognize(png.read_bytes()), ensure_ascii=False))
        parser = L.BoardRuns()
        parser.feed(json.loads(cache.read_text())["html"])
        parser.close()
        text = " ".join("".join(r.get("text", " ") for r in parser.runs).split())
        bw = WORD.findall(text)
        a, b = seg["source"]
        heard = english(words, a - 1.0, b + 1.0)
        times, how = match(bw, heard)
        # 第二遍：片尾回放那份转写，平移到片头
        second = [{"t": w["t"], "b": w["b"] - lag, "e": w["e"] - lag} for w in ending_words
                  if a - 1.0 <= (w["b"] + w["e"]) / 2 - lag <= b + 1.0] if lag is not None else []
        times2, how2 = match(bw, second) if second else ([None] * len(bw), [None] * len(bw))
        boards.append({"stage": seg["stage"], "picked": seg["picked"], "source": [a, b], "text": text, "words": bw,
                       "heard": " ".join(w["t"] for w in heard), "asr": times, "how": how, "asr2": times2, "how2": how2,
                       "heard_used": sum(1 for h in how if h in ("same", "spelling", "similar"))})
    # 老方法：每块板书和它那段原声强制对齐（时间从原素材开头算）
    rows = [{"text": bd["text"], "start": max(0.0, bd["source"][0] - s0 - 1.5), "end": min(s1 - s0, bd["source"][1] - s0 + 1.5)}
            for bd in boards]
    (out / "text.json").write_text(json.dumps(rows))
    subprocess.run([ALIGN_PY, ALIGN, str(src16), str(out / "text.json"), str(out / "sphinx.json")], check=True)
    sphinx = json.loads((out / "sphinx.json").read_text())
    for bd, sp in zip(boards, sphinx):
        # 统一成「原素材开头 = 0」
        bd["asr"] = [[round(x - s0, 3) for x in t] if t else None for t in bd["asr"]]
        bd["asr2"] = [[round(x - s0, 3) for x in t] if t else None for t in bd["asr2"]]
        bd["sphinx"] = sp
    # 合起来：转写定位置，旧法在每句话的小范围里（转写时间前后各 0.4 秒）把边界修准；
    # 旧法修出的和转写差 0.6 秒以上，说明对错了，这句用转写的时间
    chunks = []
    for n, bd in enumerate(boards):
        ends, k = [], 0
        ms = list(WORD.finditer(bd["text"]))
        for i, m in enumerate(ms):
            tail = bd["text"][m.end(): ms[i + 1].start() if i + 1 < len(ms) else None]
            if re.search(r"[.?!]", tail) or i == len(ms) - 1:
                ends.append(i + 1)
        start = 0
        for e in ends:
            ts = [t for t in bd["asr"][start:e] if t]
            if ts:
                chunks.append({"board": n, "from": start, "to": e,
                               "text": " ".join(m.group(0) for m in ms[start:e]),
                               "start": max(0.0, ts[0][0] - 0.4), "end": min(s1 - s0, ts[-1][1] + 0.4)})
            start = e
    def sphinx_run(items, name):
        (out / f"{name}.json").write_text(json.dumps(items))
        subprocess.run([ALIGN_PY, ALIGN, str(src16), str(out / f"{name}.json"), str(out / f"{name}-times.json")], check=True)
        return json.loads((out / f"{name}-times.json").read_text())

    def agrees(words, span, got):
        # 长词（3 个字母以上）都要和转写差不到 0.6 秒；I、a、to 这种短词转写本来就不准，以旧法为准
        if not got:
            return False
        far = [w for w, a, g in zip(words, span, got) if a and abs(a[0] - g[0]) > 0.6]
        return all(len(norm(w)) <= 2 for w in far) and len(far) <= 2

    for bd in boards:
        bd["mix"], bd["mix_by"] = [list(t) if t else None for t in bd["asr"]], ["asr"] * len(bd["asr"])
    retry = []
    for ch, got in zip(chunks, sphinx_run(chunks, "chunks")):
        bd = boards[ch["board"]]
        span, words = bd["asr"][ch["from"]:ch["to"]], bd["words"][ch["from"]:ch["to"]]
        if agrees(words, span, got):
            for k, g in enumerate(got):
                bd["mix"][ch["from"] + k], bd["mix_by"][ch["from"] + k] = g, "refined"
            continue
        # 整句不行：去掉转写里没有的词（板书写了、实际没这么说），剩下连着的小段（2 个词以上）各修一次
        k = ch["from"]
        while k < ch["to"]:
            if bd["how"][k] in ("filled", "shared", None):
                k += 1
                continue
            j = k
            while j < ch["to"] and bd["how"][j] not in ("filled", "shared", None):
                j += 1
            if j - k >= 2:
                ts = bd["asr"][k:j]
                retry.append({"board": ch["board"], "from": k, "to": j, "text": " ".join(bd["words"][k:j]),
                              "start": max(0.0, ts[0][0] - 0.3), "end": min(s1 - s0, ts[-1][1] + 0.3)})
            k = j
    if retry:
        for ch, got in zip(retry, sphinx_run(retry, "retry")):
            bd = boards[ch["board"]]
            if agrees(bd["words"][ch["from"]:ch["to"]], bd["asr"][ch["from"]:ch["to"]], got):
                for k, g in enumerate(got):
                    bd["mix"][ch["from"] + k], bd["mix_by"][ch["from"] + k] = g, "refined"
    for bd, sp in zip(boards, sphinx):
        n = len(bd["words"])
        clips = []
        # 切片段：整块（两种方法各一份）+ 开头、中间、结尾各 3 个词（转写时间）
        picks = [("all", 0, n)] + [(name, max(0, i), min(n, i + 3)) for name, i in
                                   (("head", 0), ("mid", n // 2 - 1), ("tail", n - 3))]
        for name, i, j in picks:
            for method in ("asr", "sphinx", "mix"):
                t = (sp or [None] * n) if method == "sphinx" else bd[method]
                if j <= i or not t[i] or not t[j - 1]:
                    continue
                f = f"{bd['stage']}-{name}-{method}.mp3"
                cut(d / "audio", s0 + t[i][0], s0 + t[j - 1][1], out / "clips" / f)
                clips.append({"name": name, "method": method, "file": f, "words": " ".join(bd["words"][i:j]),
                              "span": [t[i][0], t[j - 1][1]]})
        # 两种方法差 0.2 秒以上的单词：各切一份，听谁对（连同前后各一个词，单个短词太短听不出来）
        for k in range(n):
            x, y = bd["asr"][k], (sp or [None] * n)[k]
            if not (x and y) or abs(x[0] - y[0]) < 0.2 and abs(x[1] - y[1]) < 0.2:
                continue
            for method, t in (("asr", bd["asr"]), ("sphinx", sp), ("mix", bd["mix"])):
                f = f"{bd['stage']}-w{k}-{method}.mp3"
                cut(d / "audio", s0 + t[k][0], s0 + t[k][1], out / "clips" / f)
                clips.append({"name": f"w{k}", "method": method, "file": f, "words": bd["words"][k],
                              "span": t[k]})
        bd["clips"] = clips
    res = {"ep": ep, "source": [s0, s1], "ending": [e0, e1], "lag": lag, "boards": boards}
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for bd in boards:
        diffs = [abs(x[0] - y[0]) for x, y in zip(bd["asr"], bd["sphinx"] or []) if x and y]
        d2 = [abs(x[0] - y[0]) for x, y, h, h2 in zip(bd["asr"], bd["asr2"], bd["how"], bd["how2"])
              if x and y and h == "same" and h2 == "same"]
        print(ep, bd["stage"], "words", len(bd["words"]), "found", bd["heard_used"], "how",
              {k: bd["how"].count(k) for k in set(bd["how"])}, "sphinx", "ok" if bd["sphinx"] else "FAIL",
              "asr~sphinx median", round(statistics.median(diffs), 3) if diffs else None,
              "max", round(max(diffs), 3) if diffs else None,
              "asr~ending median", round(statistics.median(d2), 3) if d2 else None, flush=True)
        print("   mix refined", bd["mix_by"].count("refined"), "of", len(bd["words"]), flush=True)
        print("   board:", bd["text"][:300], flush=True)
        print("   heard:", bd["heard"][:300], flush=True)


if __name__ == "__main__":
    picks = json.loads(Path(sys.argv[1]).read_text())
    root = Path(sys.argv[2])
    for ep in sorted({p["ep"] for p in picks}):
        run(ep, [p for p in picks if p["ep"] == ep], root / str(ep))
