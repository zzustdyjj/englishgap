"""Lee pronunciation lessons: split an episode into teaching segments, and time each board word.

Pure Python (no audio, no models), so it can be tested on saved skeletons and transcripts.

- segments(skeleton, transcript): which part of the source each board teaches, and where the teacher starts
  talking about it (the first Chinese character after the replay).
- find_words(board_words, heard): find the board words in the Aliyun transcript of the source, in order.
- refine(...): PocketSphinx results for each sentence, accepted only where they agree with the transcript.
"""
import re
from difflib import SequenceMatcher

WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*")
STRONG = 0.80  # a real replay of the original audio: score and length
STRONG_SECONDS = 3.0
ADVANCE = 1.0  # a group must reach this much further into the source to start a new teaching segment
CHINESE = re.compile(r"[一-鿿]")

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def segments(skeleton, transcript):
    """Teaching segments: [{"source": [a, b], "replay": [v0, v1], "window": [w0, w1], "cue": t or None}].

    Video pattern: full source, replay A, board A, replay A+B, board B, ... , full source with subtitles.
    Only strong replays count (the original audio really plays). A group that reaches at least 1 s further into
    the source starts a new segment (A+B teaches B). The teaching window runs from the end of that group's strong
    replays to the start of the next group that advances; the ending full replay is a hard stop. The cue is the
    first Chinese character inside the window: the teacher starts explaining the board."""
    src = skeleton.get("source") or {}
    if not src.get("found"):
        return []
    s0, s1 = src["source"]
    ending = src["ending_replay"][0]
    replays = skeleton.get("replays") or []
    groups = []
    for g in skeleton.get("groups") or []:
        v0, v1 = g["video"]
        strong = [r for r in replays if v0 - 0.01 <= r["video"][0] <= v1 + 0.01
                  and r["score"] >= STRONG and r["seconds"] >= STRONG_SECONDS]
        if strong and min(r["video"][0] for r in strong) < ending - 0.5:
            groups.append({"start": min(r["video"][0] for r in strong), "end": max(r["video"][1] for r in strong),
                           "reach": min(s1, max(r["source"][1] for r in strong))})
    advancing, progress = [], s0
    for g in groups:
        if g["reach"] >= progress + ADVANCE:
            advancing.append({**g, "from": progress})
            progress = g["reach"]
    out = []
    for n, g in enumerate(advancing):
        stop = advancing[n + 1]["start"] if n + 1 < len(advancing) else ending
        if n + 1 == len(advancing):
            # already at the end of the source: the last replay before the ending ("listen once more") also closes it
            later = [x["start"] for x in groups if x["start"] > g["end"]]
            if later and progress >= s1 - ADVANCE:
                stop = min(stop, later[-1]) if later[-1] > g["end"] + 3 else stop
        w0, w1 = g["end"], stop
        if w1 - w0 < 3:
            continue
        cue = next((w["b"] for w in transcript if w0 <= w["b"] < w1 and CHINESE.search(w["t"])), None)
        out.append({"source": [round(g["from"], 2), round(g["reach"], 2)], "replay": [round(g["start"], 2), round(g["end"], 2)],
                    "window": [round(w0, 2), round(w1, 2)], "cue": None if cue is None else round(cue, 2)})
    if out:
        out[-1]["source"][1] = round(s1, 2)  # the boards together are the whole source
    return out


def say_number(n):
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else ONES[n % 10])
    if 1100 <= n <= 2099 and n % 100:  # years: 1999 -> nineteenninetynine, 2012 -> twentytwelve
        return say_number(n // 100) + say_number(n % 100)
    if n < 1000:
        return ONES[n // 100] + "hundred" + ("" if n % 100 == 0 else say_number(n % 100))
    return str(n)


def norm(word):
    w = re.sub(r"[^a-z0-9]", "", word.lower().replace("’", "'"))
    return say_number(int(w)) if w.isdigit() and len(w) <= 4 else w


def english(transcript, a, b):
    """Transcript English words whose middle falls in [a, b]."""
    return [w for w in transcript if re.search(r"[A-Za-z0-9]", w["t"]) and a <= (w["b"] + w["e"]) / 2 <= b and norm(w["t"])]


def find_words(board, heard):
    """Time each board word from the transcript words heard in the same part of the source.

    Returns (times, how): times[k] = [start, end] or None; how[k] in same / spelling / filled / shared / None.
    Same spelling -> its time. Different spelling, same letters (housemaid ~ house maid, 13 ~ thirteen) -> joined.
    Not heard (written on the board, said differently) -> the gap between its found neighbours."""
    A, B = [norm(w) for w in board], [norm(w["t"]) for w in heard]
    times, how = [None] * len(A), [None] * len(A)
    for op, i1, i2, j1, j2 in SequenceMatcher(None, A, B, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = [heard[j1 + k]["b"], heard[j1 + k]["e"]]
                how[i1 + k] = "same"
        elif op == "replace":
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
                    ahead = next((n for n in range(1, 4) if j + n < j2 and A[i] == B[j + n]), None)
                    if ahead:
                        j += ahead
                    else:
                        i += 1
                    continue
                na, nb = hit
                b0, b1 = heard[j]["b"], heard[j + nb - 1]["e"]
                total = sum(len(A[i + y]) for y in range(na)) or 1
                for x in range(na):
                    before = sum(len(A[i + y]) for y in range(x))
                    times[i + x] = [b0 + (b1 - b0) * before / total, b0 + (b1 - b0) * (before + len(A[i + x])) / total]
                    how[i + x] = "spelling"
                i, j = i + na, j + nb
    k = 0
    while k < len(A):
        if times[k]:
            k += 1
            continue
        j = k
        while j < len(A) and not times[j]:
            j += 1
        if k == 0 and j == len(A):
            break  # nothing found at all
        left = times[k - 1][1] if k else times[j][0] - 0.3 * (j - k)
        right = times[j][0] if j < len(A) else left + 0.3 * (j - k)
        if right - left >= 0.05 * (j - k):
            total = sum(max(1, len(A[x])) for x in range(k, j))
            t = left
            for x in range(k, j):
                d = (right - left) * max(1, len(A[x])) / total
                times[x], how[x] = [t, t + d], "filled"
                t += d
        else:
            # no room (the board writes "I, I", one I was heard): share the neighbour's time
            nb = j if j < len(A) else k - 1
            b0, b1 = times[nb]
            seq = list(range(k, j)) + [nb] if nb == j else [nb] + list(range(k, j))
            for n, x in enumerate(seq):
                times[x] = [b0 + (b1 - b0) * n / len(seq), b0 + (b1 - b0) * (n + 1) / len(seq)]
                if x != nb:
                    how[x] = "shared"
        k = j
    times = [[round(a, 3), round(b, 3)] if t else None for t in times for a, b in [t or (0, 0)]]
    return times, how


def sentences(text):
    """Word index ranges [from, to) of each sentence (split after . ? !)."""
    ms = list(WORD.finditer(text))
    out, start = [], 0
    for i, m in enumerate(ms):
        tail = text[m.end(): ms[i + 1].start() if i + 1 < len(ms) else None]
        if re.search(r"[.?!]", tail) or i == len(ms) - 1:
            out.append((start, i + 1))
            start = i + 1
    return out


def agrees(words, near, got, far=0.6):
    """PocketSphinx result for a sentence is trusted when every long word stays within `far` seconds of the
    transcript; short words (I, a, to) have rough transcript times, so up to two of them may differ."""
    if not got or len(got) != len(words):
        return False
    off = [w for w, a, g in zip(words, near, got) if a and abs(a[0] - g[0]) > far]
    return all(len(norm(w)) <= 2 for w in off) and len(off) <= 2


def refine_requests(board_index, words, times, how, text, length, pad=0.4):
    """Sentence-sized PocketSphinx requests around the transcript times."""
    out = []
    for a, b in sentences(text):
        ts = [t for t in times[a:b] if t]
        if ts:
            out.append({"board": board_index, "from": a, "to": b, "text": " ".join(words[a:b]),
                        "start": max(0.0, ts[0][0] - pad), "end": min(length, ts[-1][1] + pad)})
    return out


def retry_requests(req, words, times, how, length, pad=0.3):
    """A sentence PocketSphinx couldn't place: drop the words the transcript didn't hear, try the runs left."""
    out, k = [], req["from"]
    while k < req["to"]:
        if how[k] not in ("same", "spelling"):
            k += 1
            continue
        j = k
        while j < req["to"] and how[j] in ("same", "spelling"):
            j += 1
        if j - k >= 2:
            out.append({"board": req["board"], "from": k, "to": j, "text": " ".join(words[k:j]),
                        "start": max(0.0, times[k][0] - pad), "end": min(length, times[j - 1][1] + pad)})
        k = j
    return out


def apply(result, req, got):
    """Copy an accepted PocketSphinx result into `result` (list of [start, end]) and mark `by`."""
    times, by = result
    for k, g in enumerate(got):
        times[req["from"] + k] = [round(g[0], 3), round(g[1], 3)]
        by[req["from"] + k] = "refined"


def tidy(times, least=0.03):
    """Word starts never go backwards inside a board (a refined sentence next to a transcript-timed one can be
    a few hundred ms apart); every word lasts at least `least`. Ends may overlap the next word (linked speech)."""
    out, last = [], None
    for t in times:
        if not t:
            out.append(t)
            continue
        a, b = t
        if last is not None and a < last:
            a = last
        b = max(b, a + least)
        out.append([round(a, 3), round(b, 3)])
        last = a
    return out


def checks(words, times, how, start, end):
    """(problems, notes) for one board, on the raw times (before tidy()).

    Problems stop the lesson (the board was misread or a wrong frame was taken: most words are not in the
    transcript). Notes are imprecise single words (written on the board, said differently, squeezed) - the main
    words are right, so the lesson still goes out."""
    if not words:
        return ["no_words"], []
    problems, notes = [], []
    found = sum(1 for h in how if h in ("same", "spelling"))
    if found < 0.5 * len(words):
        problems.append(f"found only {found}/{len(words)} words in the transcript")
    elif found < len(words):
        notes.append(f"{len(words) - found} of {len(words)} words placed between their neighbours")
    if any(t is None for t in times):
        problems.append("untimed words")
        return problems, notes
    squeezed = [w for w, (a, b), h in zip(words, times, how) if h in ("filled", "shared", None) and b - a < 0.05]
    if squeezed:
        notes.append("squeezed: " + " ".join(squeezed))
    if times[0][0] < start - 3 or times[-1][1] > end + 3:
        problems.append("outside its part of the source")
    return problems, notes
