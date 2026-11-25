"""读法标注（纯代码）：找出句子里的发音技巧，并落到要画的字母上。

用一个文字写法检查：~t~ 划掉不读，(t) 不爆破，[..] 连读下划线，{d} 上方写实际的音，词并在一起＝连读，ʸ/ʷ＝加音，ᵂ＝弱读。
"""
from app.flow_marks import annotate


def draw(text: str) -> str:
    r = annotate(text)
    out = []
    for i, w in enumerate(r["words"]):
        s = ""
        for g in w["segs"]:
            t = g["t"]
            if "x" in g["cls"]:
                t = f"~{t}~"
            if "hold" in g["cls"]:
                t = f"({t})"
            if "u" in g["cls"]:
                t = f"[{t}]"
            if g["ruby"]:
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
    assert draw("I don't know.").startswith("I don'~t~ know")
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
