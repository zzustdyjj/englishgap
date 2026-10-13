"""导出 Excel：每个类别一张表（设计方案 v1 第 4.4 节），列按类别来定。以后搬到 Notion 时，一张表对应一个数据库。"""

from io import BytesIO

from . import taxonomy
from .models import Gap

STATUS = {"active": "学习中", "observing": "观察中", "solved": "已解决"}


def _enc(g: Gap):
    return g.encounters[-1] if g.encounters else None


def _my_words(g: Gap) -> str:
    texts = [a["text"] for e in g.encounters for a in (e.attempts or []) if a.get("text")]
    return " / ".join(dict.fromkeys(texts))


def _fixes(g: Gap) -> str:
    notes = [err.get("note") for e in g.encounters for a in (e.attempts or []) for err in a.get("errors") or []]
    return "；".join(dict.fromkeys(n for n in notes if n))


def _intent(g: Gap) -> str:
    e = _enc(g)
    return (e.question if e else "").removeprefix("想表达：").removeprefix("想表达:")


def _word(g: Gap) -> str:
    return f"{g.unit.display}（{g.unit.sense}）" if g.unit.sense else g.unit.display


def _date(g: Gap) -> str:
    e = _enc(g)
    return (e.created_at if e else g.created_at).strftime("%Y-%m-%d")


# 每个类别：(表名, [(列名, 取值函数, 列宽)])
SHEETS = {
    "单词": [("词", _word, 20), ("意思和用法", lambda g: g.answer, 40),
             ("原句", lambda g: (_enc(g) and _enc(g).source_text) or "", 40),
             ("卡在哪", lambda g: g.label, 10), ("状态", lambda g: STATUS.get(g.status, g.status), 10), ("日期", _date, 12)],
    "表达": [("表达", _word, 28), ("想表达的意思", _intent, 28), ("我当时的说法", _my_words, 32),
             ("说明", lambda g: g.answer, 40), ("卡在哪", lambda g: g.label, 10),
             ("状态", lambda g: STATUS.get(g.status, g.status), 10), ("日期", _date, 12)],
    "语法": [("我的原句", lambda g: _my_words(g) or g.recall_question.removeprefix("改正："), 36),
             ("改正", _fixes, 28), ("规则说明", lambda g: g.answer, 40), ("语法点", lambda g: g.unit.display, 22),
             ("状态", lambda g: STATUS.get(g.status, g.status), 10), ("日期", _date, 12)],
    "发音": [("单词 / 音", _word, 20), ("问题", lambda g: (_enc(g) and _enc(g).question) or "", 30),
             ("正确发音提示", lambda g: g.answer, 40), ("状态", lambda g: STATUS.get(g.status, g.status), 10), ("日期", _date, 12)],
    "听力": [("原句", lambda g: (_enc(g) and _enc(g).source_text) or g.unit.display, 40),
             ("我听成了", _my_words, 28), ("原因 / 说明", lambda g: g.answer, 40),
             ("有原音", lambda g: "有" if any(e.clip_path or e.audio_path for e in g.encounters) else "", 8),
             ("状态", lambda g: STATUS.get(g.status, g.status), 10), ("日期", _date, 12)],
    "语用": [("场景", lambda g: (_enc(g) and _enc(g).scene) or "", 30), ("我的说法", _my_words, 30),
             ("更合适的说法", _word, 28), ("为什么", lambda g: g.answer, 40),
             ("状态", lambda g: STATUS.get(g.status, g.status), 10), ("日期", _date, 12)],
}


def category_of(g: Gap) -> str:
    return g.category or taxonomy.guess_category(g.unit.unit_type, g.gap_type)


def build(gaps: list[Gap]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    by_cat: dict[str, list[Gap]] = {c: [] for c in taxonomy.CATEGORIES}
    for g in gaps:
        by_cat.setdefault(category_of(g), []).append(g)
    head_fill = PatternFill("solid", fgColor="FFE9DC")
    for cat, cols in SHEETS.items():
        ws = wb.create_sheet(cat)
        ws.append([name for name, _, _ in cols])
        for cell in ws[1]:
            cell.font = Font(bold=True)
            cell.fill = head_fill
        for g in sorted(by_cat.get(cat, []), key=_date, reverse=True):
            ws.append([str(fn(g) or "") for _, fn, _ in cols])
        for i, (_, _, width) in enumerate(cols):
            ws.column_dimensions[chr(ord("A") + i)].width = width
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
