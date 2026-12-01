"""听力板块（独立试验，先不接 GAP 库）：按句精听、点词标出卡点、听原声切片、打字问 Iris。

资料来自「资料」里的音频 / 视频（处理时已切好句子、每个词带时间，存在 Material.listen）。
这里只存这个用户的精听状态（ListenLab），讲解和问答都按需调用模型，结果存起来不重复花钱。"""
import json
import os
import re
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, llm, starter
from ..db import get_db
from ..models import ListenLab, Material

router = APIRouter()

# 客户端可以直接写的字段（讲解、问答只由服务器写）
CLIENT_KEYS = {"marks", "marks1", "heat", "heat2", "pass", "stuck2", "pos"}
MODEL = lambda: config.VOICE_MODEL  # noqa: E731  能听原声的模型

EXPLAIN_SYSTEM = """你在陪一个中国英语学习者精听一段英语音频。会给你：资料标题、这一句的原文和前后几句、他在这一句里标出的词，以及这一句的原声。
原文以给你的文字为准，拼写都是对的，不要说哪个词拼错了。
他的标记：「没听出」= 这个词他认识，看到文字就懂，只是听的时候没认出来；「不认识」= 他不知道这个词或这个说法。

对每个标出的词给三项：
- sound：这个词在【这一句原声里】实际是怎么读的、为什么难听出来。依据你听到的原声，具体到这里，比如「work as 连成一个音 wor-kas」「hardly ever 读得很轻很快，ever 的 v 几乎听不到」「英音，after 的 a 读 /ɑː/」「cultures 读得短，像两个音节挤在一起」。一句话。原声里没有特别之处，就说「读法正常，主要是语速快」，不要编造。
- meaning：在这一句里的意思，中文一句话。如果它属于一个固定说法（如 take out the bins、fair share、pull your weight），按整个说法解释；如果是人名、地名、节目名、机构名，直接说它是什么（如「BBC 国际广播频道的名字」）。
- phrase：它所属的固定说法；不属于就留空。

只输出 JSON：{"words": [{"k": 词序号, "sound": "...", "meaning": "...", "phrase": "..."}]}"""

ASK_SYSTEM = """你是英语私教 Iris，正在陪学生精听一段英语音频。学生边听边打字问你，问题通常很短（几个词、半句话）。
会给你：资料标题、他问的那一句的原文（标着 ▶）和前后几句、他在这一句标过的卡点、之前在这一句上的问答，以及这一句的原声（如果有）。

回答规则：
- 原文以给你的文字为准。学生打字可能有错别字、只打半个词、中英夹杂，按他想问的那个意思理解，不要评论或纠正他的拼写。
- 先直接回答他问的那一点，两三句话，中文为主，引用原文的词保留英文。不要罗列，不要展开他没问的。
- 他问某处听不出来：说清原声里实际怎么读、为什么难（连读、弱读、吞音、口音、语速），依据原声，不要编造。
- 他问意思：说在这一句里的意思；是专有名词、节目名、比喻还是字面意思，直接说清楚。
- 他选中了词：问题就是针对这几个词的，只讲这几个词在这一句里的情况。
- 他问的不是某一句（没有 ▶）：按整段资料回答。"""


class ExplainIn(BaseModel):
    i: int
    words: list[int] = Field(default_factory=list, max_length=40)


class AskIn(BaseModel):
    i: int | None = None
    q: str = Field(min_length=1, max_length=500)
    words: list[int] = Field(default_factory=list, max_length=40)  # 这一句里选中的词（词序号）


def _media(db: Session, material_id: int) -> Material:
    m = db.get(Material, material_id)
    if m is None or not m.listen:
        raise HTTPException(404, "这份资料没有可以精听的音频")
    return m


def _state(db: Session, material_id: int) -> ListenLab:
    row = db.get(ListenLab, material_id)
    if row is None:
        row = ListenLab(material_id=material_id, data={})
        db.add(row)
    return row


def _merge_words(ws: list) -> list:
    """识别把 it's 拆成 it / ' / s、把 % 单独成词：没有字母数字的符号并进前一个词，撇号后面那一截也并进来。"""
    out, glue = [], False
    for b, e, t in ws:
        if out and (glue or not re.search(r"[A-Za-z0-9]", t)):
            out[-1] = [out[-1][0], e, out[-1][2] + t]
            glue = t in ("'", "’")
        else:
            out.append([b, e, t])
            glue = False
    return out


def _sentences(m: Material) -> list[dict]:
    return [{**s, "w": _merge_words(s.get("w") or [])} for s in m.listen["sentences"]]


def _sentence(m: Material, i: int) -> dict:
    for s in _sentences(m):
        if s["i"] == i:
            return s
    raise HTTPException(404, "没有这一句")


def _clip(m: Material, s: dict) -> Path | None:
    """这一句的原声（前后各留 0.25 秒）→ 临时 WAV；失败就不带原声。"""
    src = config.UPLOAD_DIR / m.listen["audio"]
    fd, name = tempfile.mkstemp(suffix=".wav", prefix="ll-")
    os.close(fd)
    out = Path(name)
    try:
        r = subprocess.run([config.FFMPEG, "-v", "error", "-y", "-ss", f"{max(0, s['s'] - 0.25):.2f}", "-to", f"{s['e'] + 0.25:.2f}",
                            "-i", str(src), "-ac", "1", "-ar", "16000", str(out)], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        out.unlink(missing_ok=True)
        return None
    if r.returncode != 0 or out.stat().st_size < 2000:
        out.unlink(missing_ok=True)
        return None
    return out


def _context(m: Material, i: int, before: int = 3, after: int = 2) -> str:
    lines = []
    for s in m.listen["sentences"]:
        if i - before <= s["i"] <= i + after:
            lines.append(f"{'▶' if s['i'] == i else ' '} {s['i']}. {s['text']}")
    return "\n".join(lines)


def _plain(v) -> str:
    """讲解是一行字：去掉模型顺手加的 Markdown 粗体、斜体。"""
    return re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", str(v or "")).strip()


def _word_notes(text: str) -> list[dict]:
    """模型有时给一个 {"words": [...]}，有时一词一个 {...} 连着写：都收下。"""
    dec, out, pos = json.JSONDecoder(), [], 0
    while (start := text.find("{", pos)) != -1:
        try:
            obj, pos = dec.raw_decode(text, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        if isinstance(obj, dict):
            out.extend(x for x in obj.get("words") or [] if isinstance(x, dict))
            if "k" in obj:
                out.append(obj)
    if not out:
        raise llm.LLMError(f"模型没有按格式返回：{text[:120]}")
    return out


def _call(system: str, text: str, clip: Path | None) -> str:
    content = [{"type": "text", "text": text}]
    if clip is not None:
        content.append(llm.audio_part(clip))
    try:
        return llm.complete([{"role": "system", "content": system}, {"role": "user", "content": content}], model=MODEL())
    finally:
        if clip is not None:
            clip.unlink(missing_ok=True)


@router.get("/api/listen-lab")
def lab_list(db: Session = Depends(get_db)):
    """有原声、切好句子的资料（音频、视频、贴链接加的），附上精听进度。"""
    starter.provision(db)  # 第一次打开听力：先放进练手素材
    rows = db.execute(select(Material.id, Material.title, Material.kind, Material.created_at, Material.part_label,
                             func.json_extract(Material.listen, "$.duration"),
                             func.json_array_length(Material.listen, "$.sentences"))
                      .where(Material.listen.is_not(None), Material.status == "ready",
                             func.coalesce(func.json_array_length(Material.listen, "$.sentences"), 0) > 0)
                      .order_by(Material.id.desc())).all()
    states = {r.material_id: r.data or {} for r in db.scalars(select(ListenLab)).all()}
    out = []
    for mid, title, kind, created, part_label, duration, count in rows:
        st = states.get(mid, {})
        out.append({"id": mid, "title": title, "kind": kind, "created_at": created.isoformat(), "part_label": part_label,
                    "duration": duration, "sentences": count, "pos": st.get("pos") or 0,
                    "stuck": len(set(st.get("marks") or {}) | set(st.get("marks1") or {})), "pass": st.get("pass") or 1})
    return out


@router.get("/api/listen-lab/{material_id}")
def lab_get(material_id: int, db: Session = Depends(get_db)):
    m = _media(db, material_id)
    row = db.get(ListenLab, material_id)
    return {"id": m.id, "title": m.title, "kind": m.kind, "link": m.link, "audio_url": f"/uploads/{m.listen['audio']}",
            "duration": m.listen["duration"], "sentences": _sentences(m), "state": (row.data if row else {}) or {}}


@router.put("/api/listen-lab/{material_id}/state")
def lab_save(material_id: int, body: dict, db: Session = Depends(get_db)):
    _media(db, material_id)
    row = _state(db, material_id)
    row.data = {**(row.data or {}), **{k: v for k, v in body.items() if k in CLIENT_KEYS}}
    row.updated_at = datetime.now()
    db.commit()
    return {"ok": True}


@router.post("/api/listen-lab/{material_id}/explain")
def lab_explain(material_id: int, body: ExplainIn, db: Session = Depends(get_db)):
    """标出的词：原声里怎么读、在这句里什么意思。讲过的词直接用存下的。"""
    m = _media(db, material_id)
    s = _sentence(m, body.i)
    row = _state(db, material_id)
    data = dict(row.data or {})
    notes = dict(data.get("notes") or {})
    have = dict(notes.get(str(body.i)) or {})
    marks = ((data.get("marks") or {}).get(str(body.i)) or {})
    todo = [k for k in body.words if 0 <= k < len(s["w"]) and str(k) not in have]
    if todo:
        label = {"miss": "没听出", "unknown": "不认识"}
        listed = "\n".join(f"- 词序号 {k}：{s['w'][k][2]}（{label.get(marks.get(str(k)), '没听出')}）" for k in todo)
        text = (f"资料：{m.title}\n\n这一句（▶）和前后几句：\n{_context(m, body.i)}\n\n"
                f"这一句按词编号：{' '.join(f'{k}:{w[2]}' for k, w in enumerate(s['w']))}\n\n他标出的词：\n{listed}")
        try:
            got = _word_notes(_call(EXPLAIN_SYSTEM, text, _clip(m, s)))
        except llm.LLMError as e:
            raise HTTPException(502, f"讲解没出来：{str(e)[:120]}")
        for w in got:
            try:
                k = int(w.get("k"))
            except (TypeError, ValueError):
                continue
            if k in todo:
                have[str(k)] = {key: _plain(w.get(key)) for key in ("sound", "meaning", "phrase")}
        notes[str(body.i)] = have
        data["notes"] = notes
        row.data = data
        db.commit()
    return {"i": body.i, "notes": have}


@router.post("/api/listen-lab/{material_id}/ask")
def lab_ask(material_id: int, body: AskIn, db: Session = Depends(get_db)):
    """打字问 Iris：带上当前这一句（原文、原声、卡点、之前的问答）。"""
    m = _media(db, material_id)
    row = _state(db, material_id)
    data = dict(row.data or {})
    qa = list(data.get("qa") or [])
    clip = None
    sel = []
    if body.i is not None:
        s = _sentence(m, body.i)
        marks = ((data.get("marks") or {}).get(str(body.i)) or {})
        opened = str(body.i) in (data.get("marks") or {})
        label = {"unknown": "不认识", "focus": "他选出来问过的", "peek": "盲听时没听出、掀开看了"}
        stuck = [f"{s['w'][int(k)][2]}（{label.get(v, '没听出')}）" for k, v in sorted(marks.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0)
                 if v and k.isdigit() and int(k) < len(s["w"])]
        sel = sorted({k for k in body.words if 0 <= k < len(s["w"])})
        picked = " ".join(s["w"][k][2] for k in sel)
        prior = [x for x in qa if x.get("i") == body.i][-4:]
        text = (f"资料：{m.title}\n\n{_context(m, body.i)}\n\n"
                + ("这一句他盲听没听出来，掀开看了原文。\n" if opened else "")
                + (f"他在这一句标过的词：{'、'.join(stuck)}\n\n" if stuck else "\n" if opened else "")
                + ("之前在这一句上的问答：\n" + "\n".join(f"问：{x['q']}\n答：{x['a']}" for x in prior) + "\n\n" if prior else "")
                + (f"他这次选中问的词（按原文顺序）：{picked}\n" if sel else "")
                + f"他现在问：{body.q}")
        clip = _clip(m, s)
    else:
        whole = " ".join(s["text"] for s in m.listen["sentences"])[:12000]
        prior = [x for x in qa if x.get("i") is None][-4:]
        text = (f"资料：{m.title}\n\n全文：\n{whole}\n\n"
                + ("之前的问答：\n" + "\n".join(f"问：{x['q']}\n答：{x['a']}" for x in prior) + "\n\n" if prior else "")
                + f"他现在问：{body.q}")
    try:
        answer = re.sub(r"^\s*Iris\s*[:：]\s*", "", _call(ASK_SYSTEM, text, clip).strip())
    except llm.LLMError as e:
        raise HTTPException(502, f"Iris 没回上来：{str(e)[:120]}")
    item = {"i": body.i, "q": body.q.strip(), "a": answer, "t": time.time()}
    if body.i is not None and sel:
        item["w"] = sel
    qa.append(item)
    data["qa"] = qa
    row.data = data
    db.commit()
    return item
