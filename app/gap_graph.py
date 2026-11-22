"""Project one account's catalog and cards without loading messages, audio or card answers."""
import re
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config, gap_tree, taxonomy
from .models import Encounter, Gap, GapCard, Unit

COLORS = dict(zip(gap_tree.categories(), ("#f6c77a", "#f0955a", "#e0607a", "#b65cc0", "#6f86e6", "#3fbfb2")))
ENGLISH = re.compile(r"[A-Za-z]+(?:[-’'][A-Za-z]+)*(?: +[A-Za-z]+(?:[-’'][A-Za-z]+)*)*")


def short_label(title):
    phrases = ENGLISH.findall(title)
    # A repeated focus word can appear inside the quoted example as well as alone.
    return next((p for p in phrases if sum(p.lower() in q.lower().split() for q in phrases) > 1),
                phrases[0] if phrases else title[:12])


def graph_for(db: Session):
    catalog = gap_tree.tree()
    nodes = {}
    edges = []
    paths = {}
    episodes = defaultdict(list)

    def branch(key, label, kind, parent=None, category=None, example=""):
        node = dict(id=key, label=label, kind=kind, count=0, depth=0, category=category,
                    color=COLORS.get(category, "#98949d"))
        if parent:
            node.update(parent=parent, depth=nodes[parent]["depth"] + 1)
            edges.append(dict(source=parent, target=key, kind="tree"))
        if example:
            node["example"] = example
        nodes[key] = node

    def walk(source, path):
        key = "/".join(path)
        children = source.get("children", [])
        kind = "category" if len(path) == 1 else "branch" if children else "leaf"
        branch(key, source["name"], kind, "/".join(path[:-1]) or "root", path[0], source.get("example"))
        if kind == "leaf":
            paths[path[0], gap_tree.SEP.join(path[1:])] = key
        for child in children:
            walk(child, [*path, child["name"]])

    branch("root", "英语", "root")
    for category in catalog["categories"]:
        walk(category, [category["name"]])

    encounters = select(func.count(Encounter.id)).where(Encounter.gap_id == Gap.id).scalar_subquery()
    query = select(Gap.id, Gap.unit_id, Gap.category, Gap.gap_type, Gap.status, Gap.stability, Gap.lapses,
                   Gap.created_at, Gap.recall_question, Unit.unit_type, Unit.display, GapCard.title_override,
                   GapCard.title, GapCard.category.label("card_category"), GapCard.leaf, GapCard.direction,
                   GapCard.role, GapCard.episode, encounters.label("encounters")).join(
                       Unit, Unit.id == Gap.unit_id).outerjoin(GapCard, GapCard.gap_id == Gap.id).where(
                           Unit.ignored.is_(False)).order_by(Gap.id)
    for row in db.execute(query):
        cat = row.card_category or row.category or taxonomy.guess_category(row.unit_type, row.gap_type)
        cat = gap_tree.LEGACY_CATEGORY.get(cat, cat)
        if cat not in COLORS:
            cat = "其他"
            if cat not in nodes:
                branch(cat, cat, "category", "root", cat)
        leaf = paths.get((cat, row.leaf))
        if not leaf:
            leaf = f"{cat}/未归类"
            if leaf not in nodes:
                branch(leaf, "未归类", "leaf", cat, cat)
        parent = leaf
        while parent:
            nodes[parent]["count"] += 1
            parent = nodes[parent].get("parent")
        meta = row.episode or {}
        day = meta.get("day") or (row.created_at - timedelta(hours=config.DAY_START_HOUR)).date().isoformat()
        episode = f"{day}#{meta['index']}" if meta.get("day") and meta.get("index") is not None else ""
        title = row.title_override or row.title or row.recall_question or row.display
        key = f"gap:{row.id}"
        nodes[key] = dict(id=key, kind="gap", gap_id=row.id, unit_id=row.unit_id, label=title,
                          short=short_label(title), parent=leaf, leaf=leaf, category=cat, day=day,
                          direction=row.direction or "", role=row.role or "", episode=episode,
                          encounters=row.encounters, status=row.status, stability=row.stability, lapses=row.lapses)
        edges.append(dict(source=leaf, target=key, kind="attach"))
        if episode:
            episodes[episode].append(nodes[key])
    for group in episodes.values():
        main = next((n for n in group if n["role"] == "main"), group[0])
        for n in group:
            if n is not main:
                edges.append(dict(source=main["id"], target=n["id"], kind="same_episode"))
    return dict(tree_version=catalog["version"], nodes=list(nodes.values()), edges=edges)
