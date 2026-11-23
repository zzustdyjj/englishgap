"""语流标注（美式）：用 CMU 发音词典加规则，找出一句话里的连读、弱读、闪音、失爆、同化、省音、s 后不送气。

只按规则标「自然语速下通常会怎样」，不是唯一读法。词典查不到的词不标。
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
# 虚词的弱读（句末、停顿前不弱读）；值是弱读后的音素
WEAK = {"a": "AH0", "an": "AH0 N", "the": "DH AH0", "to": "T AH0", "of": "AH0 V", "and": "AH0 N", "for": "F ER0", "from": "F R AH0 M",
        "at": "AH0 T", "can": "K AH0 N", "are": "ER0", "was": "W AH0 Z", "were": "W ER0", "has": "HH AH0 Z", "have": "HH AH0 V",
        "had": "HH AH0 D", "them": "DH AH0 M", "him": "IH0 M", "her": "ER0", "you": "Y AH0", "your": "Y ER0", "than": "DH AH0 N",
        "but": "B AH0 T", "as": "AH0 Z", "or": "ER0", "would": "W AH0 D", "could": "K AH0 D", "should": "SH AH0 D"}
AUX_DO = {"do": "D AH0", "does": "D AH0 Z"}  # 只在后面跟代词时（do you / does he）
YS = {"you", "your", "yet", "year", "yesterday"}
FUSE = {"T": "tʃ", "D": "dʒ", "S": "ʃ", "Z": "ʒ"}
EXPLAIN = {
    "link": "辅音接元音：前一个词的尾音直接滑到后一个词的开头，中间不停顿。",
    "glide_j": "元音接元音：中间自然带出一个轻轻的 /j/，像 see‿(j)it。",
    "glide_w": "元音接元音：中间自然带出一个轻轻的 /w/，像 do‿(w)it。",
    "glide_r": "r 结尾接元音：r 和后面的元音连在一起。",
    "flap": "闪音（美式）：t/d 夹在元音之间，舌尖轻轻一弹，听起来像很轻的 d。",
    "merge": "同音合并：前一个词的尾音和后一个词的开头相同，只发一次，稍微拖长。",
    "plosion": "失爆：爆破音后面紧跟辅音，前面那个只做口型、憋住气不爆出来。",
    "nasal": "不完全爆破：爆破音后面跟 m/n/l，不单独爆开，直接从鼻腔或舌侧出气。",
    "assim": "同化：t/d/s/z 碰上 you 这类 /j/ 开头的词，合成 /tʃ/ /dʒ/ /ʃ/ /ʒ/。",
    "elide": "省音：辅音夹在辅音中间时，t/d 常常直接省掉。",
    "weak": "弱读：虚词在句中不重读，元音弱化成 /ə/，读得又轻又快。",
    "unasp": "s 后不送气（课本叫浊化）：s 后面的 p/t/k 不送气，听起来像 b/d/g。",
}
LABEL = {"link": "连读", "glide_j": "连读", "glide_w": "连读", "glide_r": "连读", "flap": "闪音", "merge": "合并", "plosion": "失爆",
         "nasal": "失爆", "assim": "同化", "elide": "省音", "weak": "弱读", "unasp": "不送气"}


@lru_cache(maxsize=1)
def lexicon() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in DICT.read_text(encoding="utf-8").splitlines():
        word, _, phones = line.partition(" ")
        if "(" not in word:  # 只取第一种读法
            out[word] = phones.split("#")[0].split()
    return out


def base(p: str) -> str:
    return re.sub(r"\d", "", p)


def is_vowel(p: str | None) -> bool:
    return bool(p) and base(p) in VOWELS


def ipa(phones: list[str]) -> str:
    out = []
    for p in phones:
        b, stress = base(p), p[-1] if p[-1].isdigit() else ""
        out.append("ə" if b == "AH" and stress == "0" else "ʌ" if b == "AH" else "ɚ" if b == "ER" and stress == "0" else "ɝ" if b == "ER" else IPA.get(b, p))
    return "".join(out)


def tokens(text: str) -> list[dict]:
    """词和它后面有没有停顿（标点）。"""
    out = []
    for m in re.finditer(r"[A-Za-z]+(?:'[A-Za-z]+)?|[,.;:!?—–]", text):
        t = m.group()
        if t[0].isalpha():
            out.append({"text": t, "pause": False})
        elif out:
            out[-1]["pause"] = True
    if out:
        out[-1]["pause"] = True
    return out


def annotate(text: str) -> dict:
    lex = lexicon()
    words = tokens(text)
    for i, w in enumerate(words):
        key = w["text"].lower()
        phones = list(lex.get(key, []))
        w.update(phones=phones, known=bool(phones), weak=False, marks=[], drop=None, flap=[])
        nxt = words[i + 1]["text"].lower() if i + 1 < len(words) else ""
        if not w["pause"] and i > 0 and key in WEAK:
            w["phones"], w["weak"] = WEAK[key].split(), True
        elif not w["pause"] and key in AUX_DO and nxt in {"you", "we", "they", "i", "he", "she"}:
            w["phones"], w["weak"] = AUX_DO[key].split(), True
        elif i == 0 and not w["pause"] and key in {"to", "of", "for", "from", "at", "and", "a", "an", "the"}:
            w["phones"], w["weak"] = WEAK[key].split(), True
        if key == "the" and w["weak"] and is_vowel((lex.get(nxt) or [None])[0]):
            w["phones"] = ["DH", "IY0"]  # 元音前读 /ði/
        # 词内：闪音（元音或 r 之后、非重读元音之前的 t/d），s 后不送气
        ph = w["phones"]
        for j in range(1, len(ph) - 1):
            b = base(ph[j])
            if b in {"T", "D"} and (is_vowel(ph[j - 1]) or base(ph[j - 1]) == "R") and is_vowel(ph[j + 1]) and ph[j + 1][-1] == "0":
                w["flap"].append(j); w["marks"].append("flap")
            if b in {"P", "T", "K"} and base(ph[j - 1]) == "S" and (is_vowel(ph[j + 1]) or base(ph[j + 1]) in {"R", "L"}):
                w["marks"].append("unasp")
        if w["weak"]:
            w["marks"].append("weak")

    joins = []
    for i in range(len(words) - 1):
        a, b = words[i], words[i + 1]
        kind = None
        if not a["pause"] and a["phones"] and b["phones"]:
            last, prev, first = base(a["phones"][-1]), (base(a["phones"][-2]) if len(a["phones"]) > 1 else None), base(b["phones"][0])
            if last in FUSE and b["text"].lower() in YS:
                kind = "assim"
            elif last == first and last not in VOWELS:
                kind = "merge"
            elif last in {"T", "D"} and prev and prev not in VOWELS and prev not in {"R", "L"} and not is_vowel(b["phones"][0]) and first not in {"Y", "HH"}:
                kind = "elide"; a["drop"] = len(a["phones"]) - 1
            elif last in {"T", "D"} and prev and (prev in VOWELS or prev == "R") and is_vowel(b["phones"][0]):
                kind = "flap"; a["flap"].append(len(a["phones"]) - 1)
            elif last in STOPS and (first in STOPS or first in {"CH", "JH"}):
                kind = "plosion"
            elif last in STOPS and first in {"M", "N", "L"}:
                kind = "nasal"
            elif is_vowel(b["phones"][0]):
                kind = ("glide_j" if last in {"IY", "EY", "AY", "OY"} else "glide_w" if last in {"UW", "OW", "AW"}
                        else "glide_r" if last in {"ER", "R"} else None if last in VOWELS else "link")
        joins.append({"i": i, "kind": kind, "label": LABEL.get(kind), "linked": kind in {"link", "glide_j", "glide_w", "glide_r", "flap", "assim", "merge"}})

    out_words = []
    for w in words:
        ph = list(w["phones"])
        sounds = [("ɾ" if k in w["flap"] else None) for k in range(len(ph))]
        shown = "".join(f"({ipa([p])})" if k == w["drop"] else sounds[k] or ipa([p]) for k, p in enumerate(ph))
        out_words.append({"text": w["text"], "ipa": shown if ph else "", "known": w["known"], "weak": w["weak"], "pause": w["pause"],
                          "marks": sorted(set(w["marks"]))})
    for j in joins:  # 同化：把两边合成的音写在第二个词前面
        if j["kind"] == "assim":
            a, b = out_words[j["i"]], out_words[j["i"] + 1]
            fused = FUSE[base(words[j["i"]]["phones"][-1])]
            a["ipa"] = a["ipa"][: -len(ipa([words[j["i"]]["phones"][-1]]))] or a["ipa"]
            b["ipa"] = fused + b["ipa"][1:]
    kinds = sorted({j["kind"] for j in joins if j["kind"]} | {m for w in out_words for m in w["marks"]},
                   key=lambda k: list(EXPLAIN).index(k))
    rules = []
    for k in kinds:
        where = [f"{out_words[j['i']]['text']} {out_words[j['i'] + 1]['text']}" for j in joins if j["kind"] == k] + \
                [w["text"] for w in out_words if k in w["marks"]]
        rules.append({"kind": k, "label": LABEL[k], "explain": EXPLAIN[k], "where": where})
    return {"words": out_words, "joins": joins, "rules": rules}
