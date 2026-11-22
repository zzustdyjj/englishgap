"""The GAP classification tree: six categories, each a tree of branches ending in leaves.

The tree lives in gap_tree.json (exported from the reviewed mind map, 2026-11-22). A card is filed
under one leaf, written as its path below the category, joined by " / ", e.g. "意义 / 色彩 / 褒贬与态度".
Each category also has the directions a GAP can take: 英→中 (could not understand English),
中→英 (could not say it), 不地道 / 不得体 (said it, but unnatural or inappropriate), 听 / 说 for sound.
"""

import json
from functools import cache
from pathlib import Path

SEP = " / "
# Categories used before the tree (2026-11-22) and where their cards go now.
LEGACY_CATEGORY = {"发音": "语音", "听力": "语音"}


@cache
def tree() -> dict:
    return json.loads((Path(__file__).with_name("gap_tree.json")).read_text(encoding="utf-8"))


def categories() -> tuple[str, ...]:
    return tuple(c["name"] for c in tree()["categories"])


def directions(category: str) -> tuple[str, ...]:
    for c in tree()["categories"]:
        if c["name"] == category:
            return tuple(c["directions"])
    return ()


def _walk(node, path):
    if "children" not in node:
        yield path, node
        return
    for child in node["children"]:
        yield from _walk(child, [*path, child["name"]])


@cache
def leaves() -> dict[str, list[tuple[str, dict]]]:
    """Category -> [(leaf path below the category, leaf)]."""
    return {c["name"]: [(SEP.join(p), leaf) for p, leaf in _walk(c, [])] for c in tree()["categories"]}


def is_leaf(category: str, path: str) -> bool:
    return any(p == path for p, _ in leaves().get(category, ()))


def catalog() -> str:
    """Compact text listing of every leaf, for the organizing model's prompt."""
    lines = []
    for c in tree()["categories"]:
        lines.append(f"## {c['name']}（方向：{'、'.join(c['directions'])}）")
        lines += [f"- {path}（例：{leaf['example']}）" for path, leaf in leaves()[c["name"]]]
    return "\n".join(lines)
