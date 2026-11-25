"""读法标注（纯代码）：找出句子里的发音技巧，并落到要画的字母上。

用一个文字写法检查：~t~ 划掉不读，(t) 不爆破，[..] 连读下划线，{d} 上方写实际的音，词并在一起＝连读，ʸ/ʷ＝加音，ᵂ＝弱读。
"""
from app.flow_marks import annotate


def draw(text: str) -> str:
    r = annotate(text)
    out = []
    for i, w in enumerate(r["words"]):
        s = ""
        segs = w["segs"]
        for k, g in enumerate(segs):
            t = g["t"]
            if "x" in g["cls"]:
                t = f"~{t}~"
            if "hold" in g["cls"]:
                t = f"({t})"
            if "u" in g["cls"]:
                t = f"[{t}]"
            last_of_group = k + 1 == len(segs) or segs[k + 1]["rid"] != g["rid"]
            if g["ruby"] and last_of_group:  # 同一个小字跨几段时，只在最后写一次（前端也只画一个）
                t = f"{t}{{{g['ruby']}}}"
            s += t
        out.append(s + ("ᵂ" if w["weak"] else ""))
        if i < len(r["joins"]):
            j = r["joins"][i]
            out.append({"y": "ʸ", "w": "ʷ"}.get(j["glide"], "") if j["tight"] else " ")
    return "".join(out)


def kinds(text: str) -> dict[str, list[str]]:
    return {x["kind"]: x["where"] for x in annotate(text)["rules"]}


def test_linking_joins_words_and_underlines_the_link():
    assert draw("Look at it.") == "Loo[k][a][t]{d}ᵂ[it]"
    assert kinds("Look at it.")["link"] == ["Look at", "at it"]
    assert draw("pick it up") == "pi[ck][i][t]{d}[up]"


def test_several_techniques_in_one_gap():
    k = kinds("Look at it.")
    assert "flap" in k and "link" in k  # at it：闪音 + 连读
    assert draw("Tell him I said hi.") == "Te[ll]~h~[im]ᵂ[I] said hi"  # h 脱落 + 连读


def test_dropped_letters_are_struck_out():
    assert draw("next day") == "nex~t~ day"
    assert draw("I don't know.").startswith("I don'~t~{dunno} know")
    assert draw("Twenty people") == "Twen~t~y people"
    assert "cas~t~together" in draw("cast together")  # 同音合并：只划 t
    assert draw("some more") == "so~m~emore"


def test_assimilation_writes_the_new_sound_above():
    assert draw("Did you eat yet?").startswith("Di[d]{j}[y]ouᵂ")
    assert "di(d)n'[t]{ch}[y]ou" in draw("Why didn't you finish college?")  # 同化 + 鼻腔爆破
    assert "mi[s]{sh}" in draw("I miss you a lot.") or "mi[ss]{sh}" in draw("I miss you a lot.")


def test_held_stops_and_glides():
    assert draw("good book") == "goo(d) book"
    assert draw("go out") == "goʷout"
    assert draw("the end of it").startswith("theᵂʸe")


def test_have_is_weak_only_as_an_auxiliary():
    assert "~h~[ave]ᵂ" in draw("I should have told him.")
    assert "ha[ve][any]" in draw("Do you have any idea?")  # 「有」：重读，h 照读


def test_r_links_like_a_consonant():
    assert "figu[re][ou]" in draw("I need to figure out the plan.")
    assert "afte[r][all]" in draw("after all")


def test_pauses_and_unknown_words_stop_linking():
    assert draw("anything else, and I") .startswith("anythi[ng][e]lse a")
    assert draw("Xyzzyq at home") == "Xyzzyq atᵂ home"  # 查不到的词：它和 at 之间不连


def notes(text: str) -> dict[str, str]:
    return {p["text"]: p["note"] for p in annotate(text)["places"]}


def test_each_place_gets_one_short_note():
    assert notes("Can you help me?")["help me"] == "p 几乎不发音（不爆破）"
    n = notes("I should have told him about it.")
    assert n["told him"] == "him 的 h 不发音，d 连到 im 上"
    assert n["about it"] == "t 读成轻的 d，连到 it 上"
    assert notes("Why didn't you finish college?")["didn't you"] == "t 和 y 合成 ch"


def test_colloquial_reductions_only_where_they_happen():
    assert notes("I am going to call her later.")["going to"] == "口语常读 gonna"
    assert "going to" not in notes("I am going to the store.")
    assert notes("I don't know.")["don't know"].endswith("口语常读 dunno")
    assert "口语常读 kinda" in notes("It's kind of cold.")["kind of"]


def test_places_have_a_color_and_can_be_spoken():
    r = annotate("I should have told him about it.")
    by = {p["text"]: p for p in r["places"]}
    assert by["told him"]["group"] == "h" and by["told him"]["say"] == "told him"
    assert by["about it"]["group"] == "t"
    assert by["should have"]["group"] == "red"  # shoulda：口语缩读优先
    # 句子里这一处的字母都画同一个颜色，并指回这一处
    told = next(w for w in r["words"] if w["text"] == "told")
    assert {(g["pid"], g["group"]) for g in told["segs"] if g["pid"]} == {(by["told him"]["pid"], "h")}
    assert r["joins"][3]["tight"] and r["joins"][3]["group"] == "h"  # told 和 him 中间的空格也画线


def test_weak_words_are_grouped_by_why():
    by = {p["pid"]: p for p in annotate("I need to see the doctor and him.")["places"] if p["kind"] == "weak"}
    assert set(by) == {"weak:prep", "weak:art", "weak:conj"}
    assert "介词" in by["weak:prep"]["note"] and by["weak:prep"]["say"] is None
