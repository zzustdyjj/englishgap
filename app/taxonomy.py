"""GAP 的分类：类别（学的是什么）+ 标签（卡在哪）。见 docs/设计方案_v1_语音优先的Iris.md 第 4 节。

旧代码按 gap_type（看不懂 / 不会用 / 说错写错 / 听不出 / 分不清）判重、出题、判卷，这里负责两套之间的换算。
"""

CATEGORIES = ("单词", "表达", "语法", "发音", "听力", "语用")
LABELS = ("不懂", "说不出", "说错", "不地道", "分不清")

_LABEL_TO_GAP_TYPE = {"不懂": "看不懂", "说不出": "不会用", "说错": "说错写错", "不地道": "不会用", "分不清": "分不清"}
_UNIT_TO_CATEGORY = {"word": "单词", "chunk": "表达", "expression": "表达", "grammar": "语法", "pronunciation": "发音",
                     "pragmatics": "语用"}
# 类别缺省时对应的单元类型（模型没给 unit.type 时用）
CATEGORY_UNIT = {"单词": "word", "表达": "chunk", "语法": "grammar", "发音": "pronunciation", "听力": "expression",
                 "语用": "expression"}


def gap_type_of(category: str, label: str) -> str:
    if category == "听力":
        return "听不出"
    return _LABEL_TO_GAP_TYPE.get(label, "看不懂")


def guess_category(unit_type: str | None, gap_type: str | None) -> str:
    if gap_type == "听不出":
        return "听力"
    return _UNIT_TO_CATEGORY.get(unit_type or "", "表达")


def guess_label(gap_type: str | None, evidence_kind: str | None = None) -> str:
    if gap_type == "说错写错":
        return "说错"
    if gap_type == "不会用":
        return "不地道" if (evidence_kind or "").startswith("不地道") else "说不出"
    if gap_type == "分不清":
        return "分不清"
    return "不懂"


def normalize(item: dict, unit_type: str | None) -> tuple[str, str, str]:
    """从模型输出的一条记录里取出 (类别, 标签, gap_type)；缺的、写错的按旧字段推断。"""
    category = item.get("category") if item.get("category") in CATEGORIES else None
    label = item.get("label") if item.get("label") in LABELS else None
    old_type = item.get("gap_type")
    if category is None:
        category = guess_category(unit_type, old_type)
    if label is None:
        label = guess_label(old_type, (item.get("evidence") or {}).get("kind"))
    return category, label, gap_type_of(category, label)


def skills_of(category: str) -> list[str]:
    """旧的“读听说写”字段：导出等老代码还在用。听力类算听，其余在语音对话里都算说。"""
    return ["听"] if category == "听力" else ["说"]
