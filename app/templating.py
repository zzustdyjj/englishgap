"""模板与导出。

模板是结构化的（不是自由排版的文件），这样同一个模板能导出成各种格式，用户或 AI 改起来也简单可靠：
    模板 = 文档标题 + 怎么分组 + 怎么排序 + 每一条的标题 + 依次排列的若干“块”
    每块 = 名称 + 内容来源（系统字段，或“AI 补全”）+ 样式
渲染时先把 GAP 按模板整理成一份中间文档，再分别输出为网页 / Markdown / Excel。
"""

import base64
import hashlib
import html
import io
import json
import mimetypes
import re
import zipfile
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, llm
from .models import AIFieldValue, Gap
from .prompts import AI_FIELD_SYSTEM

# ---------- 可用的内容来源 ----------

# 来源 → (中文名, 类型)。类型：text 文字 | list 多条文字 | image 截图 | audio 录音
FIELDS = {
    "unit": ("单词/表达", "text"),
    "unit_with_sense": ("单词/表达（含义项）", "text"),
    "sense": ("义项", "text"),
    "meaning": ("意思（有义项用义项，没有用要点）", "text"),
    "unit_type": ("单元类型", "text"),
    "gap_type": ("GAP 类型", "text"),
    "skills": ("类别（读听说写）", "text"),
    "question": ("回忆问题", "text"),
    "answer": ("答案/要点", "text"),
    "scenes": ("情景", "list"),
    "source_texts": ("原句", "list"),
    "attempts": ("我的原话与错误", "list"),
    "clarified": ("当时弄清楚了什么", "list"),
    "material": ("来源资料", "list"),
    "images": ("截图", "image"),
    "audios": ("录音", "audio"),
    "first_seen": ("第一次遇到", "text"),
    "last_seen": ("最近遇到", "text"),
    "times": ("遇到次数", "text"),
    "status": ("状态", "text"),
    "mastery": ("掌握程度", "text"),
    "progress": ("复习进度", "text"),
    "reviews": ("复习记录", "list"),
    "ai": ("AI 补全（自己写要什么）", "text"),
}
# 样式：line 名称和内容在同一行 | paragraph 名称一行、内容另起 | bold 加粗 | italic 斜体 | list 列表 | quote 引用
STYLES = {"line": "同一行", "paragraph": "另起一段", "bold": "加粗", "italic": "斜体", "list": "列表", "quote": "引用"}
GROUPS = {"none": "不分组", "skill": "按类别（读听说写）", "gap_type": "按 GAP 类型", "unit_type": "按单元类型", "date": "按日期"}
SORTS = {"recent": "最近遇到的在前", "oldest": "最早遇到的在前", "alpha": "按字母顺序"}

SKILL_GROUP_NAMES = {"读": "阅读与词汇", "听": "听力", "说": "口语表达", "写": "写作表达"}
UNIT_TYPE_NAMES = {"word": "单词", "chunk": "词块", "expression": "表达", "grammar": "语法", "pronunciation": "发音"}
STATUS_NAMES = {"active": "学习中", "observing": "观察中", "solved": "已解决"}
VERDICT_NAMES = {"pass": "通过", "partial": "基本通过", "fail": "未通过", "solved": "标为已解决"}


def _block(label, source, style="line", show_label=True, prompt=None):
    b = {"label": label, "source": source, "style": style, "show_label": show_label}
    if prompt:
        b["prompt"] = prompt
    return b


# ---------- 内置模板（只读，可以复制一份再改） ----------

BUILTIN_TEMPLATES = {
    "by_skill": {
        "name": "分类整理（按读听说写分组）",
        "spec": {
            "title": "英语 GAP 整理",
            "group_by": "skill",
            "sort": "recent",
            "item_title": ["unit_with_sense"],
            "blocks": [
                _block("类型", "gap_type"),
                _block("要点", "answer", "paragraph"),
                _block("情景", "scenes", "list"),
                _block("原句", "source_texts", "quote"),
                _block("我的原话", "attempts", "list"),
                _block("截图", "images", show_label=False),
                _block("录音", "audios", show_label=False),
            ],
        },
    },
    "general": {
        "name": "通用卡片",
        "spec": {
            "title": "英语 GAP 卡片",
            "group_by": "none",
            "sort": "recent",
            "item_title": ["unit_with_sense"],
            "blocks": [
                _block("回忆问题", "question", "bold"),
                _block("要点", "answer", "paragraph"),
                _block("情景", "scenes", "list"),
                _block("截图", "images", show_label=False),
                _block("掌握程度", "mastery"),
            ],
        },
    },
    "table": {
        "name": "单词表（适合导出 Excel）",
        "spec": {
            "title": "单词表",
            "group_by": "none",
            "sort": "alpha",
            "item_title": ["unit"],
            "blocks": [
                _block("义项", "sense"),
                _block("要点", "answer"),
                _block("原句", "source_texts", "list"),
                _block("遇到次数", "times"),
            ],
        },
    },
    "speaking": {
        "name": "口语表达卡",
        "spec": {
            "title": "口语表达",
            "group_by": "none",
            "sort": "recent",
            "item_title": ["unit"],
            "blocks": [
                _block("想表达", "question", "bold"),
                _block("自然说法", "answer", "paragraph"),
                _block("我当时说的", "attempts", "list"),
                _block("录音", "audios", show_label=False),
            ],
        },
    },
    "listening": {
        "name": "听力笔记",
        "spec": {
            "title": "听力笔记",
            "group_by": "none",
            "sort": "recent",
            "item_title": ["unit"],
            "blocks": [
                _block("原句", "source_texts", "quote"),
                _block("要点", "answer", "paragraph"),
                _block("录音", "audios", show_label=False),
            ],
        },
    },
}


# ---------- 规范化（导入、AI 修改、手动修改后都要过一遍，保证模板合法） ----------

def normalize_spec(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    blocks = []
    for b in raw.get("blocks") or []:
        if not isinstance(b, dict) or b.get("source") not in FIELDS:
            continue
        kind = FIELDS[b["source"]][1]
        style = b.get("style") if b.get("style") in STYLES else ("list" if kind == "list" else "line")
        block = {
            "label": str(b.get("label") or FIELDS[b["source"]][0]).strip()[:40],
            "source": b["source"],
            "style": style,
            "show_label": b.get("show_label") is not False,
        }
        if b["source"] == "ai":
            prompt = str(b.get("prompt") or b.get("label") or "").strip()[:200]
            if not prompt:
                continue
            block["prompt"] = prompt
        blocks.append(block)
    title_sources = raw.get("item_title")
    if isinstance(title_sources, str):
        title_sources = [title_sources]
    title_sources = [s for s in (title_sources or []) if s in FIELDS and FIELDS[s][1] == "text" and s != "ai"]
    return {
        "title": str(raw.get("title") or "英语 GAP 整理").strip()[:60],
        "group_by": raw.get("group_by") if raw.get("group_by") in GROUPS else "none",
        "sort": raw.get("sort") if raw.get("sort") in SORTS else "recent",
        "item_title": title_sources or ["unit_with_sense"],
        "blocks": blocks,
    }


def schema_description() -> str:
    """给 AI 看的模板格式说明（导入、修改模板时用）。"""
    fields = "\n".join(f"- {k}：{v[0]}（{ {'text': '文字', 'list': '多条', 'image': '截图', 'audio': '录音'}[v[1]] }）"
                       for k, v in FIELDS.items())
    return f"""模板是一个 JSON：
{{
  "title": "文档标题",
  "group_by": {" | ".join(f'"{k}"' for k in GROUPS)}（{"；".join(f"{k}={v}" for k, v in GROUPS.items())}）,
  "sort": {" | ".join(f'"{k}"' for k in SORTS)}（{"；".join(f"{k}={v}" for k, v in SORTS.items())}）,
  "item_title": ["每一条标题用的来源，可多个，如 unit_with_sense"],
  "blocks": [
    {{"label": "这一块的名称", "source": "内容来源", "style": "样式", "show_label": true}},
    {{"label": "音标", "source": "ai", "prompt": "这个词的美式音标", "style": "line", "show_label": true}}
  ]
}}
内容来源（source）只能从下面选：
{fields}
系统里没有的内容（音标、词性、例句、近义词、词根等），用 source="ai" 并在 prompt 里写清楚要什么，导出时由 AI 补全。
样式（style）：{"；".join(f"{k}={v}" for k, v in STYLES.items())}。截图、录音不用管样式。"""


# ---------- 从 GAP 取值 ----------

def _date(dt) -> str:
    return dt.strftime("%Y-%m-%d") if dt else ""


def _field(gap: Gap, source: str):
    u, encs = gap.unit, gap.encounters
    if source == "unit":
        return u.display
    if source == "unit_with_sense":
        return f"{u.display}（{u.sense}）" if u.sense else u.display
    if source == "sense":
        return u.sense or ""
    if source == "meaning":
        return u.sense or gap.answer
    if source == "unit_type":
        return UNIT_TYPE_NAMES.get(u.unit_type, u.unit_type)
    if source == "gap_type":
        return gap.gap_type
    if source == "skills":
        return "、".join(gap.skills)
    if source == "question":
        return gap.recall_question
    if source == "answer":
        return gap.answer
    if source == "scenes":
        return [f"{_date(e.created_at)} {e.scene}".strip() for e in encs if e.scene]
    if source == "source_texts":
        return list(dict.fromkeys(e.source_text for e in encs if e.source_text))
    if source == "attempts":
        out = []
        for e in encs:
            for a in e.attempts or []:
                errs = "；".join(f"{x['point']}{'：' + x['note'] if x.get('note') else ''}" for x in a.get("errors") or [])
                out.append(f"“{a['text']}”" + (f"（{errs}）" if errs else ""))
        return out
    if source == "clarified":
        return [e.clarified for e in encs if e.clarified]
    if source == "material":
        from .materials import segment_label
        out = []
        for e in encs:
            if e.material is not None:
                pos = segment_label(e.material.segments, e.material_seg) if e.material_seg is not None else ""
                out.append(f"《{e.material.title}》{' ' + pos if pos else ''}")
        return list(dict.fromkeys(out))
    if source == "images":
        return [e.image_path for e in encs if e.image_path]
    if source == "audios":
        return [e.audio_path for e in encs if e.audio_path]
    if source == "first_seen":
        return _date(encs[0].created_at) if encs else ""
    if source == "last_seen":
        return _date(encs[-1].created_at) if encs else ""
    if source == "times":
        return str(len(encs))
    if source == "status":
        return STATUS_NAMES.get(gap.status, gap.status)
    if source == "mastery":
        if any(r.mode in ("text", "voice") and r.verdict == "pass" for r in gap.reviews):
            return "独立说出"
        return encs[-1].level if encs else ""
    if source == "progress":
        from .schedule import SOLVE_STREAK
        return "已解决" if gap.status == "solved" else f"连续答对 {gap.streak}/{SOLVE_STREAK}"
    if source == "reviews":
        return [f"{_date(r.created_at)} {VERDICT_NAMES.get(r.verdict, r.verdict)}" + (f"：{r.answer_text}" if r.answer_text else "")
                for r in gap.reviews]
    return ""


def _last_seen(gap: Gap) -> datetime:
    return gap.encounters[-1].created_at if gap.encounters else gap.created_at


def _group_name(gap: Gap, group_by: str) -> str:
    if group_by == "skill":
        return SKILL_GROUP_NAMES.get(gap.skills[0] if gap.skills else "", "其他")
    if group_by == "gap_type":
        return gap.gap_type
    if group_by == "unit_type":
        return UNIT_TYPE_NAMES.get(gap.unit.unit_type, "其他")
    if group_by == "date":
        return _date(_last_seen(gap))
    return ""


# ---------- AI 补全 ----------

def _ai_key(prompt: str) -> str:
    return hashlib.sha1(prompt.encode()).hexdigest()[:16]


def fill_ai_fields(db: Session, gaps: list[Gap], spec: dict) -> tuple[dict, list[str]]:
    """为模板里的 AI 补全块取值：同一单元、同一要求只生成一次，结果存库。
    返回 ({(unit_id, prompt): 值}, 警告)。"""
    values: dict[tuple[int, str], str] = {}
    warnings: list[str] = []
    units = list({g.unit_id: g.unit for g in gaps}.values())
    answers = {g.unit_id: g.answer for g in gaps}
    for prompt in dict.fromkeys(b["prompt"] for b in spec["blocks"] if b["source"] == "ai"):
        key = _ai_key(prompt)
        cached = db.scalars(select(AIFieldValue).where(AIFieldValue.field_key == key,
                                                       AIFieldValue.unit_id.in_([u.id for u in units]))).all()
        for c in cached:
            values[(c.unit_id, prompt)] = c.value
        missing = [u for u in units if (u.id, prompt) not in values]
        for i in range(0, len(missing), 30):
            batch = missing[i : i + 30]
            lines = "\n".join(
                f"{u.id}. {u.display}" + (f"（{u.sense}）" if u.sense else "") + f" —— {answers.get(u.id, '')[:80]}"
                for u in batch
            )
            try:
                raw = llm.complete([
                    {"role": "system", "content": AI_FIELD_SYSTEM},
                    {"role": "user", "content": f"要补充的内容：{prompt}\n\n单元列表：\n{lines}"},
                ])
                got = {int(it["id"]): str(it.get("value") or "").strip()
                       for it in llm.parse_json(raw).get("items") or [] if isinstance(it, dict) and str(it.get("id", "")).isdigit()}
            except (llm.LLMError, ValueError, TypeError):
                warnings.append(f"“{prompt}”这一项 AI 补全失败，暂时留空")
                continue
            for u in batch:
                if got.get(u.id):
                    values[(u.id, prompt)] = got[u.id]
                    db.add(AIFieldValue(unit_id=u.id, field_key=key, prompt=prompt, value=got[u.id]))
        db.commit()
    return values, warnings


# ---------- 中间文档 ----------

def build_doc(db: Session, gaps: list[Gap], spec: dict, limit: int | None = None, title_suffix: str = "") -> dict:
    """按模板把 GAP 整理成中间文档：{title, total, groups: [{name, items: [{title, blocks}]}], warnings}。"""
    if spec["sort"] == "alpha":
        gaps = sorted(gaps, key=lambda g: g.unit.display.lower())
    else:
        gaps = sorted(gaps, key=_last_seen, reverse=spec["sort"] == "recent")
    if spec["group_by"] == "skill":  # 读听说写按固定顺序
        order = list(SKILL_GROUP_NAMES.values()) + ["其他"]
        gaps = sorted(gaps, key=lambda g: order.index(_group_name(g, "skill")))
    elif spec["group_by"] in ("gap_type", "unit_type"):
        gaps = sorted(gaps, key=lambda g: _group_name(g, spec["group_by"]))
    total = len(gaps)
    shown = gaps[:limit] if limit else gaps
    ai_values, warnings = fill_ai_fields(db, shown, spec)

    groups: list[dict] = []
    for g in shown:
        name = _group_name(g, spec["group_by"])
        if not groups or groups[-1]["name"] != name:
            groups.append({"name": name, "items": []})
        blocks = []
        for b in spec["blocks"]:
            if b["source"] == "ai":
                value, kind = ai_values.get((g.unit_id, b["prompt"]), ""), "text"
            else:
                value, kind = _field(g, b["source"]), FIELDS[b["source"]][1]
            if not value:
                continue
            blocks.append({**b, "kind": kind, "value": value, "ai": b["source"] == "ai"})
        title = "　".join(v for v in (_field(g, s) for s in spec["item_title"]) if v)
        groups[-1]["items"].append({"title": title, "blocks": blocks})
    return {"title": spec["title"] + title_suffix, "total": total, "shown": len(shown),
            "groups": groups, "warnings": warnings, "generated_at": datetime.now()}


# ---------- 输出：网页（内联样式，粘贴到 OneNote / Word 也能保留格式） ----------

def _data_uri(path: str) -> str | None:
    file = config.UPLOAD_DIR / path
    if not file.exists():
        return None
    mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(file.read_bytes()).decode()}"


_E = html.escape
_AI_TAG = '<span style="font-size:11px;color:#8a6d00;border:1px solid #e0c060;border-radius:3px;padding:0 3px;margin-left:4px">AI 补充</span>'


def _html_block(b: dict, embed_media: bool) -> str:
    label = f'<span style="color:#666">{_E(b["label"])}：</span>' if b["show_label"] else ""
    ai = _AI_TAG if b["ai"] else ""
    value, kind, style = b["value"], b["kind"], b["style"]
    if kind == "image":
        imgs = "".join(f'<img src="{_data_uri(p) if embed_media else "images/" + p}" style="max-width:100%;max-height:360px;display:block;margin:4px 0">'
                       for p in value if not embed_media or _data_uri(p))
        return f'<div style="margin:6px 0">{label}{imgs}</div>'
    if kind == "audio":
        if not embed_media:
            return f'<div style="margin:6px 0">{label}（{len(value)} 段录音）</div>'
        return "".join(f'<div style="margin:6px 0">{label}<audio controls src="{_data_uri(p)}"></audio></div>' for p in value if _data_uri(p))
    items = value if isinstance(value, list) else [value]
    if style == "list" or (kind == "list" and len(items) > 1 and style in ("line", "paragraph")):
        lis = "".join(f"<li>{_E(x).replace(chr(10), '<br>')}</li>" for x in items)
        return f'<div style="margin:6px 0">{label}{ai}<ul style="margin:2px 0 2px 20px;padding:0">{lis}</ul></div>'
    text = "<br>".join(_E(x).replace(chr(10), "<br>") for x in items)
    if style == "bold":
        text = f"<b>{text}</b>"
    elif style == "italic":
        text = f"<i>{text}</i>"
    elif style == "quote":
        text = f'<span style="display:block;border-left:3px solid #ccc;padding-left:8px;color:#444;font-style:italic">{text}</span>'
    if style in ("paragraph", "quote"):
        return f'<div style="margin:6px 0">{label}{ai}<div style="margin-top:2px">{text}</div></div>'
    return f'<div style="margin:6px 0">{label}{text}{ai}</div>'


def render_fragment(doc: dict, embed_media: bool = True) -> str:
    """文档主体（不含 <html>），用于预览和复制粘贴。"""
    parts = []
    for grp in doc["groups"]:
        if grp["name"]:
            parts.append(f'<h2 style="font-size:20px;margin:22px 0 8px;border-bottom:2px solid #2f6fed;padding-bottom:4px">{_E(grp["name"])}</h2>')
        for item in grp["items"]:
            blocks = "".join(_html_block(b, embed_media) for b in item["blocks"])
            parts.append(f'<div style="margin:12px 0;padding:10px 14px;border:1px solid #ddd;border-radius:8px">'
                         f'<div style="font-size:18px;font-weight:bold;margin-bottom:4px">{_E(item["title"])}</div>{blocks}</div>')
    return "\n".join(parts)


def render_html(doc: dict, auto_print: bool = False) -> str:
    script = "<script>window.addEventListener('load',()=>setTimeout(()=>print(),300))</script>" if auto_print else ""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_E(doc["title"])}</title>
<style>body{{font:15px/1.6 system-ui,-apple-system,"Microsoft YaHei",sans-serif;color:#1f2328;max-width:860px;margin:0 auto;padding:16px}}
@media print{{audio{{display:none}} div{{break-inside:avoid}}}}</style>{script}</head>
<body><h1 style="font-size:24px;margin:8px 0">{_E(doc["title"])}</h1>
<p style="color:#666;font-size:13px">共 {doc["total"]} 条 · 生成于 {doc["generated_at"]:%Y-%m-%d %H:%M}</p>
{render_fragment(doc)}
</body></html>"""


# ---------- 输出：Markdown（截图、录音打包在压缩包里） ----------

def render_markdown_zip(doc: dict) -> bytes:
    lines = [f"# {doc['title']}", "", f"共 {doc['total']} 条 · 生成于 {doc['generated_at']:%Y-%m-%d %H:%M}", ""]
    media: set[str] = set()
    for grp in doc["groups"]:
        if grp["name"]:
            lines += [f"## {grp['name']}", ""]
        for item in grp["items"]:
            lines += [f"### {item['title']}", ""]
            for b in item["blocks"]:
                label = f"**{b['label']}**：" if b["show_label"] else ""
                ai = " *(AI 补充)*" if b["ai"] else ""
                value = b["value"]
                if b["kind"] == "image":
                    media.update(value)
                    lines += [label] + [f"![截图](images/{p})" for p in value] + [""]
                elif b["kind"] == "audio":
                    media.update(value)
                    lines += [label + " ".join(f"[录音{i + 1}](audio/{p})" for i, p in enumerate(value)), ""]
                elif isinstance(value, list) and (b["style"] == "list" or len(value) > 1):
                    lines += [label + ai] + [f"- {x}" for x in value] + [""]
                else:
                    text = "\n".join(value) if isinstance(value, list) else value
                    if b["style"] == "bold":
                        text = f"**{text}**"
                    elif b["style"] == "italic":
                        text = f"*{text}*"
                    elif b["style"] == "quote":
                        text = "\n".join(f"> {t}" for t in text.splitlines())
                    sep = "\n" if b["style"] in ("paragraph", "quote") and label else ""
                    lines += [f"{label}{sep}{text}{ai}", ""]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("notes.md", "\n".join(lines))
        for p in media:
            file = config.UPLOAD_DIR / p
            if file.exists():
                folder = "audio" if file.suffix.lower() in (".wav", ".mp3", ".m4a", ".webm") else "images"
                z.write(file, f"{folder}/{p}")
    return buf.getvalue()


# ---------- 输出：Excel（每块一列） ----------

def render_xlsx(doc: dict, spec: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\\/*?:\[\]]", "", doc["title"])[:31] or "GAP"
    headers = (["分组"] if spec["group_by"] != "none" else []) + ["标题"] + [
        b["label"] + ("（AI 补充）" if b["source"] == "ai" else "") for b in spec["blocks"]]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for grp in doc["groups"]:
        for item in grp["items"]:
            by_label = {(b["label"], b["source"]): b for b in item["blocks"]}
            row = ([grp["name"]] if spec["group_by"] != "none" else []) + [item["title"]]
            for b in spec["blocks"]:
                got = by_label.get((b["label"], b["source"]))
                if got is None:
                    row.append("")
                elif got["kind"] == "image":
                    row.append(f"有截图（{len(got['value'])} 张）")
                elif got["kind"] == "audio":
                    row.append(f"有录音（{len(got['value'])} 段）")
                else:
                    row.append("\n".join(got["value"]) if isinstance(got["value"], list) else got["value"])
            ws.append(row)
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, width * 1.2), 60)
        for c in col:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if isinstance(c.value, str):
                c.data_type = 's'  # learning text must never become an Excel formula
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def spec_json(spec: dict) -> str:
    return json.dumps(spec, ensure_ascii=False, indent=2)
