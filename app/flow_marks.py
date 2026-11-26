"""语流标注（美式）：只用代码——CMU 发音词典 + 规则，找出一句话里用到的发音技巧，并落到具体字母上，方便画在句子上。

画法（前端照着画）：
- 连读：两个词并在一起（join.tight），连起来的那几个字母加下划线（"u"），比如 look at → loo[kat]
- 不发音：字母划掉（"x"），比如 nex[t] day、an[d] then、tell [h]im、twen[t]y
- 不爆破：字母变浅（"hold"），嘴形做到、不出声，比如 goo(d) book
- 实际的音：字母上方写小字（ruby），比如 闪音 ge[t→d] it、同化 didn'[t→ch] you
- 加音：两个元音之间插一个小 y / w（join.glide）
- 弱读：整个词变小变淡（word.weak）

一个词缝可以同时有好几种技巧（at it：闪音 + 连读；tell him：h 脱落 + 连读）。只标自然语速下通常会这样读的地方。
词典查不到的词（人名、生词、数字）不标，它前后的词缝也不标。示范音（Google）是标准，这里只负责找和画。
"""
import re
from functools import lru_cache
from pathlib import Path

DICT = Path(__file__).parent / "lexicon" / "cmudict.dict"
VOWELS = {"AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"}
STOPS = {"P", "B", "T", "D", "K", "G"}
IPA = {"AA": "ɑ", "AE": "æ", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ", "B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "EH": "ɛ", "EY": "eɪ",
       "F": "f", "G": "ɡ", "HH": "h", "IH": "ɪ", "IY": "i", "JH": "dʒ", "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ", "OW": "oʊ",
       "OY": "ɔɪ", "P": "p", "R": "r", "S": "s", "SH": "ʃ", "T": "t", "TH": "θ", "UH": "ʊ", "UW": "u", "V": "v", "W": "w", "Y": "j",
       "Z": "z", "ZH": "ʒ"}
# 虚词的弱读（句首、句末、停顿前不弱读）；值是弱读后的音素。只收几乎总是弱读的词（that、some 这类要看语境的不收）
WEAK = {"a": "AH0", "an": "AH0 N", "the": "DH AH0", "to": "T AH0", "of": "AH0 V", "and": "AH0 N D", "for": "F ER0", "from": "F R AH0 M",
        "at": "AH0 T", "can": "K AH0 N", "are": "ER0", "was": "W AH0 Z", "were": "W ER0", "has": "HH AH0 Z", "have": "HH AH0 V",
        "had": "HH AH0 D", "them": "DH AH0 M", "him": "HH IH0 M", "her": "HH ER0", "his": "HH IH0 Z", "you": "Y AH0", "your": "Y ER0",
        "than": "DH AH0 N", "but": "B AH0 T", "as": "AH0 Z", "or": "ER0", "would": "W AH0 D", "could": "K AH0 D", "should": "SH AH0 D"}
AUX_DO = {"do": "D AH0", "does": "D AH0 Z"}  # 只在后面跟代词时（do you / does he）
H_WEAK = {"him", "her", "his", "have", "has", "had"}  # 句中弱读时 h 常不读
HAVE = {"have", "has", "had"}  # 只有作助动词（后面跟过去分词）才弱读；「有」的意思要重读：Do you have any idea
PARTICIPLES = {"been", "got", "gotten", "done", "gone", "seen", "made", "said", "told", "had", "known", "taken", "given", "heard",
               "left", "lost", "found", "thought", "brought", "bought", "come", "become", "run", "put", "read", "written", "eaten",
               "forgotten", "kept", "met", "sent", "spent", "felt", "built", "won", "paid", "sold", "taught", "caught", "let", "set",
               "cut", "hit", "hurt", "shut", "quit", "begun", "drunk", "sung", "swum", "flown", "grown", "thrown", "worn", "torn",
               "chosen", "spoken", "broken", "woken", "driven", "ridden", "fallen", "forgiven", "hidden", "bitten", "stolen", "frozen"}
# 字母落点：这个音通常写成哪些字母
PH_LETTERS = {"P": "p", "B": "b", "T": "t", "D": "d", "K": "kc", "G": "g", "M": "m", "N": "n", "S": "sc", "Z": "zs", "F": "f",
              "V": "v", "L": "l", "R": "r"}
YS = {"you", "your", "you're", "you've", "you'll", "you'd", "yet", "year", "years", "yesterday", "yourself"}
STOP_CUE = {"P": "双唇先合住", "B": "双唇先合住", "T": "舌尖先抵住上齿后方", "D": "舌尖先抵住上齿后方",
            "K": "舌根先抬起", "G": "舌根先抬起"}
FUSED_EXAMPLE = {"T": "chip 开头的 ch", "D": "jump 开头的 j", "S": "ship 开头的 sh", "Z": "vision 中间的 s"}
FUSE = {"T": "ch", "D": "j", "S": "sh", "Z": "zh"}  # 同化后的音，用学生熟悉的拼法写
VOWEL_LETTERS = set("aeiou")
EXPLAIN = {
    "link": "辅元连读：前一个词的辅音挪到后一个词上，和它的元音拼成一个音节。",
    "glide": "元元加音：前一个词元音结尾、后一个也是元音开头，中间自然滑出一个很轻的 y 或 w。",
    "flap": "闪音（美式）：t 夹在两个元音之间，舌尖轻轻一弹，听起来像很轻的 d。",
    "assim": "同化：t、d、s、z 碰上 you 这类 y 开头的词，合成 ch、j、sh、zh。",
    "merge": "同音合并：前一个词的尾音和后一个词的开头是同一个音，只读一次。",
    "elide": "省音：t 或 d 夹在两个辅音中间，直接不读。",
    "hdrop": "h 脱落：him、her、his、have 在句中不重读时，h 常常不读，前面的音直接连上。",
    "nt": "n 后的 t 不读：t 夹在 n 和不重读的元音之间，美式里常常不读（twenty → twen-ny）。",
    "hold": "不爆破：爆破音（p b t d k g）后面紧跟辅音，嘴形做到位、不送气，直接接下一个音。",
    "nasal": "鼻腔爆破：t、d 后面紧跟 n（button、didn't），舌尖不放开，气从鼻子出去。",
    "weak": "弱读：虚词在句中不重读，元音弱成 ə，读得又小又快。",
    "reduce": "口语缩读：几个高频搭配在口语里粘成一个词（gonna、wanna、kinda）。",
}
LABEL = {"link": "连读", "glide": "加音", "flap": "闪音", "assim": "合音", "merge": "同音合并", "elide": "省音", "hdrop": "h 脱落",
         "nt": "t 不发音", "hold": "不爆破", "nasal": "鼻腔爆破", "weak": "弱读", "reduce": "口语缩读"}
ORDER = list(EXPLAIN)
# 句子上画下划线用的颜色组：同一组同一个颜色
GROUP = {"link": "link", "glide": "link", "flap": "t", "nt": "t", "elide": "t", "hold": "t", "nasal": "t", "merge": "t",
         "assim": "y", "hdrop": "h", "reduce": "red", "weak": "weak"}
PRIMARY = ["reduce", "assim", "hdrop", "flap", "merge", "elide", "nt", "nasal", "hold", "link", "glide", "weak"]
# 口语缩读：(词, 词, 读法, 条件)。条件看前后的词，避免把「去某地」的 going to 当成 gonna
NOT_VERB_AFTER = {"the", "a", "an", "my", "your", "his", "her", "our", "their", "its", "this", "that", "these", "those", "school",
                  "work", "bed", "church", "town"}
REDUCE = [("going", "to", "gonna", "verb"), ("want", "to", "wanna", None), ("got", "to", "gotta", "have"),
          ("have", "to", "hafta", "verb"), ("has", "to", "hasta", "verb"),
          ("kind", "of", "kinda", None), ("sort", "of", "sorta", None), ("out", "of", "outta", None), ("lot", "of", "lotta", None),
          ("let", "me", "lemme", None), ("give", "me", "gimme", None), ("don't", "know", "dunno", "i"),
          ("should", "have", "shoulda", None), ("could", "have", "coulda", None), ("would", "have", "woulda", None),
          ("must", "have", "musta", None), ("used", "to", "useta", "verb")]


@lru_cache(maxsize=1)
def lexicon() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in DICT.read_text(encoding="utf-8").splitlines():
        word, _, phones = line.partition(" ")
        if "(" not in word:  # 只取第一种读法
            out[word] = phones.split("#")[0].split()
    return out


def base(p: str | None) -> str:
    return re.sub(r"\d", "", p or "")


def is_vowel(p: str | None) -> bool:
    return base(p) in VOWELS


def ipa(phones: list[str]) -> str:
    out = []
    for p in phones:
        b, stress = base(p), p[-1] if p[-1].isdigit() else ""
        out.append("ə" if b == "AH" and stress == "0" else "ʌ" if b == "AH" else "ɚ" if b == "ER" and stress == "0" else "ɝ" if b == "ER" else IPA.get(b, p))
    return "".join(out)


# 部分虚词在 CMU 里的第一项就是弱读。单读栏使用它们独立念出的强式。
CITATION = {"a": ["EY1"], "and": ["AE1", "N", "D"], "the": ["DH", "IY1"]}
# 用音节开头可出现的辅音组合，给多音节词的元音重音找到标记位置。
ONSETS = set("PL PR BL BR TR DR KL KR GL GR FL FR THR SHR SL SM SN SP ST SK SW TW DW KW SKW SPL SPR STR SKR".split())
PHONETIC = {"FLAP": "ɾ", "SYLN": "n̩", "R": "ɹ"}
REDUCED_IPA = {"gonna": "ˈɡənə", "wanna": "ˈwɑnə", "gotta": "ˈɡɑɾə", "hafta": "ˈhæftə",
               "hasta": "ˈhæstə", "kinda": "ˈkaɪndə", "sorta": "ˈsɔɹɾə", "outta": "ˈaʊɾə",
               "lotta": "ˈlɑɾə", "lemme": "ˈlɛmi", "gimme": "ˈɡɪmi", "dunno": "dəˈnoʊ",
               "shoulda": "ˈʃʊdə", "coulda": "ˈkʊdə", "woulda": "ˈwʊdə", "musta": "ˈmʌstə",
               "useta": "ˈjustə"}


def transcription(phones, *, connected=False):
    symbols = [PHONETIC.get(p, ipa([p])) if connected else ipa([p]) for p in phones]
    nuclei = [i for i, p in enumerate(phones) if is_vowel(p) or p == "SYLN"]
    if len(nuclei) > 1:
        for n, i in enumerate(nuclei):
            stress = phones[i][-1]
            if stress not in ("1", "2"):
                continue
            start = 0 if n == 0 else i
            if n and i > nuclei[n - 1] + 1:
                start = i - 1
                while start > nuclei[n - 1] + 1 and "".join(phones[start-1:i]) in ONSETS:
                    start -= 1
            symbols[start] = ("ˈ" if stress == "1" else "ˌ") + symbols[start]
    return "".join(symbols)


def pair_ipa(a, b, join):
    left, right = list(a["phones"]), list(b["phones"])
    if not left or not right:
        return ""
    kinds = join["kinds"]
    if "hdrop" in kinds:
        right = right[1:]
    if "assim" in kinds:
        left[-1] = {"T": "CH", "D": "JH", "S": "SH", "Z": "ZH"}[left[-1]]
        right = right[1:]
    elif "flap" in kinds:
        left[-1] = "FLAP"
    elif "merge" in kinds or "elide" in kinds:
        left.pop()
    boundary = "‿" if join["tight"] else " "
    if "assim" in kinds or "merge" in kinds:
        boundary = ""
    if "hold" in kinds:
        boundary = "̚ "
    if join["glide"]:
        boundary = "‿" + ("j" if join["glide"] == "y" else "w")
    return transcription(left, connected=True) + boundary + transcription(right, connected=True)


def tokens(text: str) -> list[dict]:
    """词和它后面有没有停顿（标点）。"""
    out = []
    for m in re.finditer(r"[A-Za-z]+(?:['’][A-Za-z]+)?|[,.;:!?—–()\"]", text):
        t = m.group()
        if t[0].isalpha():
            out.append({"text": t.replace("’", "'"), "pause": False})
        elif out:
            out[-1]["pause"] = True
    if out:
        out[-1]["pause"] = True
    return out


# ---------- 字母定位：把音落到要画的字母上 ----------
def _vowel_letter(word: str, i: int) -> bool:
    c = word[i].lower()
    return c in VOWEL_LETTERS or (c == "y" and i > 0)


def tail(word: str) -> tuple[int, int]:
    """词尾的辅音字母（连同不发音的结尾 e、撇号）：look→k，make→ke，some→me，don't→n't。"""
    end = i = len(word)
    if i > 1 and word[i - 1].lower() == "e" and not _vowel_letter(word, i - 2):
        i -= 1  # 结尾不发音的 e
    while i > 0 and (word[i - 1] == "'" or not _vowel_letter(word, i - 1)):
        i -= 1
    return (i, end) if i < end else (end - 1, end)


def last_of(word: str, letters: str) -> tuple[int, int] | None:
    """词里最后一个属于 letters 的字母（双写算一个：better 的 tt）。"""
    lw = word.lower()
    for i in range(len(lw) - 1, -1, -1):
        if lw[i] in letters:
            j = i
            while j > 0 and lw[j - 1] == lw[i]:
                j -= 1
            return (j, i + 1)
    return None


def head(word: str, start: int = 0) -> tuple[int, int]:
    """连读时后一个词要画下划线的部分：短词（at、it、up、him）整个画，长词只画开头的元音字母。"""
    if len(word) - start <= 3:
        return (start, len(word))
    i = start
    while i < len(word) and word[i].lower() in VOWEL_LETTERS:
        i += 1
    return (start, max(i, start + 1))


# ---------- 主流程 ----------
def annotate(text: str) -> dict:
    lex = lexicon()
    words = tokens(text)
    for i, w in enumerate(words):
        key = w["text"].lower()
        phones = list(lex.get(key, []))
        w["citation"] = transcription(CITATION.get(key, phones)) if phones else ""
        w.update(phones=phones, known=bool(phones), weak=False, marks=[], kinds=[])
        nxt = words[i + 1]["text"].lower() if i + 1 < len(words) else ""
        aux = key not in HAVE or nxt in PARTICIPLES or nxt.endswith("ed")
        if phones and not w["pause"] and i > 0 and key in WEAK and aux:
            w["phones"], w["weak"] = WEAK[key].split(), True
        elif phones and not w["pause"] and key in AUX_DO and nxt in {"you", "we", "they", "i", "he", "she"}:
            w["phones"], w["weak"] = AUX_DO[key].split(), True
        elif phones and i == 0 and not w["pause"] and key in {"to", "of", "for", "from", "at", "and", "a", "an", "the"}:
            w["phones"], w["weak"] = WEAK[key].split(), True
        if key == "the" and w["weak"] and is_vowel((lex.get(nxt) or [None])[0]):
            w["phones"] = ["DH", "IY0"]  # 元音前读 /ði/
        if w["weak"]:
            w["kinds"].append("weak")
        w["notes"], w["i"] = [], i
        _inside(w)

    joins = [_join(words, i) for i in range(len(words) - 1)]
    reduced = _reduce(words)

    where: dict[str, list[str]] = {}
    for w in words:
        for k in w["kinds"]:
            where.setdefault(k, []).append(w["text"])
    for j in joins:
        for k in j["kinds"]:
            if k not in ("hdrop", "assim", "merge", "elide", "hold", "flap"):  # 这些已经记在词上
                where.setdefault(k, []).append(f"{words[j['i']]['text']} {words[j['i'] + 1]['text']}")
            elif k in ("assim", "merge", "elide", "hold", "flap"):
                pair = f"{words[j['i']]['text']} {words[j['i'] + 1]['text']}"
                lst = where.setdefault(k, [])
                if words[j["i"]]["text"] in lst:
                    lst[lst.index(words[j["i"]]["text"])] = pair
                else:
                    lst.append(pair)
    rules = [{"kind": k, "label": LABEL[k], "explain": EXPLAIN[k], "where": list(dict.fromkeys(where[k]))}
             for k in sorted(where, key=ORDER.index)]
    # 每一处一条：上面是原文那几个词，下面一句说重点（按句子里的先后）
    places = []
    for i, w in enumerate(words):
        for kind, note, connected in w["notes"]:
            places.append({"text": w["text"], "kinds": [kind], "note": note, "pid": f"w{i}:{kind}",
                           "citation": [w["citation"]], "connected": transcription(connected, connected=True)})
        if i < len(joins) and joins[i]["notes"]:
            j = joins[i]
            places.append({"text": f"{w['text']} {words[i + 1]['text']}", "kinds": list(j["kinds"]), "note": "，".join(j["notes"]),
                           "pid": f"j{i}", "citation": [w["citation"], words[i+1]["citation"]],
                           "connected": pair_ipa(w, words[i+1], j)})
    for r in reduced:
        at = next((k for k, p in enumerate(places) if p["pid"] == r["pid"]), None)
        if at is None:
            places.append(r)
        else:
            places[at]["kinds"].append("reduce")
            places[at].update(note=r["note"], connected=r["connected"])
    for pl in places:
        pl["kind"] = min(pl["kinds"], key=PRIMARY.index)
        pl["group"] = GROUP[pl["kind"]]
    # 弱读放在原句的词组里对照。
    pair_ids = {p["pid"] for p in places}
    for i, w in enumerate(words[:-1]):
        if not w["weak"]:
            continue
        following = words[i + 1]["text"]
        phrase = f"{w['text']} {following}"
        pid = f"j{i}"
        if pid not in pair_ids:
            pid = f"weak:{i}"
            point = {"pid": pid, "text": phrase, "citation": [w["citation"], words[i+1]["citation"]],
                     "connected": pair_ipa(w, words[i+1], joins[i]), "kinds": ["weak"], "kind": "weak", "group": "weak",
                     "note": f"{w['text']} 轻轻带过，接着读 {following}。"}
            places.append(point)
        _mark(w, (0, len(w["text"])), "weak", None, None, pid, "weak")
    color = {pl["pid"]: pl["group"] for pl in places}  # 一处一个颜色：这一处所有字母都用它的主技巧的颜色
    for j in joins:
        j["pid"] = f"j{j['i']}" if (j["notes"] or any(pl["pid"] == f"j{j['i']}" for pl in places)) else None
        kinds = j["kinds"] + (["reduce"] if any(pl["pid"] == j["pid"] and "reduce" in pl["kinds"] for pl in places) else [])
        j["group"] = GROUP[min(kinds, key=PRIMARY.index)] if j["pid"] and kinds else None
    out_words = [{"text": w["text"], "ipa": ipa(w["phones"]) if w["phones"] else "", "known": w["known"], "weak": w["weak"],
                  "pause": w["pause"], "kinds": w["kinds"], "segs": _segs(w, color)} for w in words]
    return {"words": out_words, "joins": joins, "rules": rules, "places": places}


def _reduce(words: list[dict]) -> list[dict]:
    """口语缩读（gonna、wanna、kinda…）：在第一个词上方写口语读法。"""
    out = []
    for i in range(len(words) - 1):
        if words[i]["pause"]:
            continue
        a, b = words[i]["text"].lower(), words[i + 1]["text"].lower()
        nxt = words[i + 2]["text"].lower() if i + 2 < len(words) else ""
        prev = words[i - 1]["text"].lower() if i > 0 else ""
        for x, y, form, cond in REDUCE:
            if (a, b) != (x, y):
                continue
            if cond == "verb" and (not nxt or nxt in NOT_VERB_AFTER or words[i + 1]["pause"]):
                continue
            if cond == "have" and prev not in {"have", "has", "'ve"} and not prev.endswith("'ve") and not prev.endswith("'s"):
                continue
            if cond == "i" and prev != "i":
                continue
            w = words[i]
            w["marks"].append((0, len(w["text"]), "red", form, f"j{i}", "reduce"))
            words[i + 1]["marks"].append((0, len(words[i + 1]["text"]), "red", None, f"j{i}", "reduce"))
            if "reduce" not in w["kinds"]:
                w["kinds"].append("reduce")
            out.append({"text": f"{words[i]['text']} {words[i + 1]['text']}", "kinds": ["reduce"], "note": f"说快时，这两个词常连成 {form}。",
                        "pid": f"j{i}", "citation": [w["citation"], words[i+1]["citation"]],
                        "connected": REDUCED_IPA[form]})
            break
    return out


def _mark(w: dict, span: tuple[int, int] | None, cls: str, ruby: str | None = None, kind: str | None = None,
          pid: str | None = None, pkind: str | None = None):
    """pid：这几个字母属于哪一处（点句子能找到下面的说明）；pkind：这一处是哪种技巧（决定下划线颜色）。"""
    if span and span[0] < span[1]:
        w["marks"].append((span[0], span[1], cls, ruby, pid, pkind or kind))
        if kind and kind not in w["kinds"]:
            w["kinds"].append(kind)


def _segs(w: dict, color: dict[str, str] | None = None) -> list[dict]:
    """把标记落到字母上，再把样子相同的相邻字母合成一段：[{t, cls, ruby, rid}]。同一个 rid 的几段，上方共用一个小字。"""
    text = w["text"]
    n = len(text)
    cls: list[set] = [set() for _ in range(n)]
    rid: list[int | None] = [None] * n
    rubies: list[str] = []
    owner: list[tuple[str, str] | None] = [None] * n  # (pid, kind)：一个字母属于好几处时，取颜色最显眼的那处
    for s, e, c, r, pid, pk in w["marks"]:
        for k in range(s, e):
            cls[k].add(c)
            if pid and pk and (owner[k] is None or PRIMARY.index(pk) < PRIMARY.index(owner[k][1])):
                owner[k] = (pid, pk)
        if r and all(rid[k] is None for k in range(s, e)):
            rubies.append(r)
            for k in range(s, e):
                rid[k] = len(rubies) - 1
    for k in range(n):
        if "x" in cls[k]:
            cls[k].discard("hold")  # 划掉的就不再变浅
    out: list[dict] = []
    for k in range(n):
        key = (sorted(cls[k]), rid[k], owner[k])
        if out and (out[-1]["cls"], out[-1]["rid"], out[-1]["_own"]) == key:
            out[-1]["t"] += text[k]
        else:
            out.append({"t": text[k], "cls": key[0], "rid": key[1], "ruby": rubies[key[1]] if key[1] is not None else None,
                        "pid": owner[k][0] if owner[k] else None,
                        "group": ((color or {}).get(owner[k][0]) or GROUP[owner[k][1]]) if owner[k] else None, "_own": key[2]})
    for o in out:
        del o["_own"]
    return out


def _inside(w: dict):
    """词内：闪音（water）、n 后 t 不读（twenty）、鼻腔爆破（button、didn't）、s 后不送气（stop）。"""
    ph, lw = w["phones"], w["text"].lower()
    if not ph or w["weak"]:
        return
    nasal_end = len(ph) >= 3 and base(ph[-1]) == "N" and base(ph[-2]) == "AH" and ph[-2][-1] == "0" and base(ph[-3]) in {"T", "D"}
    for j in range(1, len(ph) - 1):
        b, prev, nxt = base(ph[j]), base(ph[j - 1]), ph[j + 1]
        unstressed_after = is_vowel(nxt) and nxt[-1] == "0"
        if b == "T" and (is_vowel(ph[j - 1]) or prev == "R") and unstressed_after and not (nasal_end and j == len(ph) - 3):
            m = re.search(r"(?<=[aeiouyr])t+(?=[aeiouy])", lw)
            if m and "flap" not in w["kinds"]:
                _mark(w, m.span(), "flap", "d", "flap", f"w{w['i']}:flap")
                w["notes"].append(("flap", "美式口语里，读到 t 时舌尖轻碰一下，听起来有点像 d。", ph[:j] + ["FLAP"] + ph[j+1:]))
        if b == "T" and prev == "N" and unstressed_after and j > 1:
            m = re.search(r"(?<=n)t(?=[aeiouy])", lw)
            if m and "nt" not in w["kinds"]:
                _mark(w, m.span(), "x", None, "nt", f"w{w['i']}:nt")
                w["notes"].append(("nt", "说快时，读完 n 可以直接接后面的元音，t 常听不出来。", ph[:j] + ph[j+1:]))
    if nasal_end:  # button、certain、written
        m = re.search(r"(t+|d+)(?=[aeiou]n$|ain$|en$|on$)", lw)
        if m:
            _mark(w, m.span(), "hold", None, "nasal", f"w{w['i']}:nasal")
            w["notes"].append(("nasal", f"{m.group()[0]} 的舌位先留住，让气从鼻子出来，接到 n。", ph[:-2] + ["SYLN"]))
    if lw.endswith(("dn't", "tn't")) and [base(p) for p in ph[-3:]] == ["AH", "N", "T"]:  # didn't、couldn't、wouldn't
        _mark(w, (len(lw) - 4, len(lw) - 3), "hold", None, "nasal", f"w{w['i']}:nasal")
        w["notes"].append(("nasal", f"{lw[-4]} 的舌位先留住，让气从鼻子出来，接到 n。", ph[:-3] + ["SYLN", "T"]))


def _join(words: list[dict], i: int) -> dict:
    a, b = words[i], words[i + 1]
    j = {"i": i, "kinds": [], "tight": False, "glide": None, "notes": []}
    pid = f"j{i}"

    def mark(w, span, cls, ruby=None, kind=None, pkind=None):
        _mark(w, span, cls, ruby, kind, pid, pkind or kind)
    if a["pause"] or not a["phones"] or not b["phones"]:
        return j
    at, bt = a["text"], b["text"]
    last, first = base(a["phones"][-1]), base(b["phones"][0])
    prev = base(a["phones"][-2]) if len(a["phones"]) > 1 else ""
    b_phones, b_start = b["phones"], 0
    # h 脱落：him / her / his / have 句中弱读时 h 不读，后面当元音开头处理
    if b["weak"] and bt.lower() in H_WEAK and first == "HH" and len(b_phones) > 1:
        mark(b, (0, 1), "x", None, "hdrop")
        j["kinds"].append("hdrop")
        j["notes"].append(f"{bt} 读轻时可以省去开头的 h")
        b_phones, b_start = b_phones[1:], 1
        first = base(b_phones[0])
    b_vowel = is_vowel(b_phones[0])

    # 同化：t/d/s/z + you → ch/j/sh/zh
    if last in FUSE and bt.lower() in YS:
        span = last_of(at, {"T": "t", "D": "d", "S": "sxc", "Z": "zs"}[last])
        if span:
            mark(a, span, "u", FUSE[last], "assim")
            mark(b, (0, 1), "u", pkind="assim")
            j["kinds"].append("assim"); j["tight"] = True
            j["notes"].append(f"{at} 最后的 /{IPA[last]}/ 和 {bt} 开头的 y 连起来，听起来像 {FUSED_EXAMPLE[last]}。")
            return j
    # 同音合并：尾音和开头是同一个辅音（some more、bad dog、black coffee）
    if last == first and last not in VOWELS:
        letters = PH_LETTERS.get(last)
        span = (last_of(at, letters) if letters else None) or tail(at)
        mark(a, span, "x", None, "merge")
        j["kinds"].append("merge"); j["tight"] = True
        j["notes"].append(f"{at} 的结尾和 {bt} 的开头都是 /{IPA[last]}/。保持口形，一次带过。")
        return j
    # 省音：辅音 + t/d + 辅音（next day、and then、don't know、slipped my）
    if last in {"T", "D"} and prev and prev not in VOWELS and not b_vowel and first not in {"Y", "HH", "W", "R"}:
        span = last_of(at, "td")
        if span:
            mark(a, (span[1] - 1, span[1]), "x", None, "elide")
            j["kinds"].append("elide")
            j["notes"].append(f"说快时，{at} 末尾的 /{IPA[last]}/ 可以略过，直接接 {bt}。")
            return j
    # 不爆破：爆破音 + 辅音（good book、got some、stop talking）
    if last in STOPS and not b_vowel and first not in {"Y", "W", "HH", "R"}:
        span = last_of(at, {"P": "p", "B": "b", "T": "t", "D": "d", "K": "kc", "G": "g"}[last])
        if span:
            mark(a, span, "hold", None, "hold")
            j["kinds"].append("hold")
            j["notes"].append(f"读到 {at} 末尾的 /{IPA[last]}/ 时，{STOP_CUE[last]}，直接接 {bt}。")
        return j
    if not b_vowel:
        return j
    # ---- 后一个词元音开头 ----
    if last == "ER":  # r 结尾的元音（figure、her）：r 连到后面，和辅元连读一样
        mark(a, tail(at), "u", pkind="link")
        mark(b, head(bt, b_start), "u", pkind="link")
        j["kinds"].append("link"); j["tight"] = True
        j["notes"].append(f"顺着 {at} 末尾的 r 音直接读 {bt[b_start:]}，中间不停。")
        return j
    if last in VOWELS:  # 元元：中间滑出 y / w（go out、I am、see it）
        g = "y" if last in {"IY", "EY", "AY", "OY"} else "w" if last in {"UW", "OW", "AW"} else None
        if g:
            j["kinds"].append("glide"); j["glide"] = g; j["tight"] = True
            j["notes"].append(f"从 {at} 滑到 {bt}，中间会自然带出一点 {g} 音，一口气读完。")
        return j
    # 辅元连读（美式 r 也算辅音：after all）；t 夹在元音之间还会闪成 d（get it、a lot of）
    span = tail(at)
    rest = bt[b_start:] if bt[b_start:b_start + 1] == "I" else bt[b_start:].lower()
    if last == "T" and (prev in VOWELS or prev == "R"):
        t_span = last_of(at, "t")
        if t_span:
            mark(a, t_span, "u", "d", "flap")
            j["kinds"].append("flap")
            j["notes"].append(f"读到 {at} 末尾的 t 时，舌尖轻碰一下，顺势读 {rest}。听起来有点像 d。")
    if "flap" not in j["kinds"]:
        j["notes"].append(f"把 {at} 末尾的 /{IPA[last]}/ 直接接到 {rest} 开头，中间不停。")
    mark(a, span, "u", pkind="link")
    mark(b, head(bt, b_start), "u", pkind="link")
    j["kinds"].append("link"); j["tight"] = True
    return j
