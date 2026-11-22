"""Build one HTML page that compares the current library with the v3 rebuild, day by day (read-only).

    python scripts/night_gap/preview_rebuild.py --reports=/path/to/reports --out=preview.html
"""

import html
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

ROLE = {"main": "主 GAP", "side": "伴随", "error": "说错"}
STYLE = """
:root{--bg:#F7F8FA;--surface:#FFF;--ink:#1C2230;--mute:#646E7E;--line:#D9DEE6;--main:#0F7A66;--side:#8A5A00;--err:#B33A3A;--accent:#2F62C9}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#13171E;--surface:#1B212B;--ink:#E5E9F0;--mute:#9AA4B3;--line:#333C4A;--main:#5CC4AE;--side:#E8B060;--err:#F08A8A;--accent:#86A8F0;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#13171E;--surface:#1B212B;--ink:#E5E9F0;--mute:#9AA4B3;--line:#333C4A;--main:#5CC4AE;--side:#E8B060;--err:#F08A8A;--accent:#86A8F0;color-scheme:dark}
body{background:var(--bg);color:var(--ink);font-family:"Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,sans-serif;font-size:15px;line-height:1.6}
.wrap{max-width:920px;margin:0 auto;padding-block:28px 48px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));display:flex;flex-direction:column;gap:14px}
h1{font-size:1.5rem;margin:0}.lede{color:var(--mute);margin:4px 0 0}
.stat{display:flex;gap:22px;flex-wrap:wrap;color:var(--mute);font-size:.9rem}.stat b{font-size:1.35rem;color:var(--ink);margin-right:4px;font-variant-numeric:tabular-nums}
details.day{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:10px 16px}
details.day>summary{cursor:pointer;font-weight:700;display:flex;gap:12px;flex-wrap:wrap;align-items:baseline}
details.day>summary span{font-weight:400;color:var(--mute);font-size:.85rem}
.ep{margin:12px 0 0;display:flex;flex-direction:column;gap:6px}.intent{color:var(--mute);font-size:.88rem;margin:0}
.card{border-left:3px solid var(--main);padding:4px 10px;display:flex;flex-direction:column;gap:2px}
.card.side{border-color:var(--side)}.card.error{border-color:var(--err)}
.q{font-weight:600}.a{margin:0}.meta{font-size:.75rem;color:var(--mute)}.fix{font-size:.8rem;color:var(--err)}
.old{margin:12px 0 0;font-size:.84rem;color:var(--mute)}.old ul{margin:4px 0 0;padding-left:1.2em}
.drop{font-size:.8rem;color:var(--mute);margin:8px 0 0}
"""


def old_cards(db_path: Path):
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    rows = db.execute("""SELECT g.id, g.created_at, COALESCE(c.title_override, c.title, u.display)
        FROM gaps g JOIN units u ON u.id = g.unit_id LEFT JOIN gap_cards c ON c.gap_id = g.id""").fetchall()
    db.close()
    by_day = defaultdict(list)
    for gid, stamp, title in rows:
        day = (datetime.fromisoformat(str(stamp)[:19]) - timedelta(hours=4)).date().isoformat()
        by_day[day].append((gid, title))
    return by_day


def render(reports, old):
    e = html.escape
    totals = Counter()
    parts = []
    for report in reports:
        day = report["day"]
        cards = [c for ep in report["episodes"] for c in ep["cards"]]
        totals.update(days=1, new=len(cards), old=len(old.get(day, [])), fixes=sum(1 for c in cards if c["fix"]),
                      errors=sum(1 for c in cards if c["role"] == "error"))
        body = []
        for ep in report["episodes"]:
            if not ep["cards"]:
                continue
            items = "".join(
                f'<div class="card {c["role"]}"><div class="q">{e(c["question"])}</div><p class="a">{e(c["answer"])}</p>'
                f'<div class="meta">{ROLE[c["role"]]} · {e(c["category"])} / {e(c["leaf"])} · {e(c["direction"])}</div>'
                + (f'<div class="fix">更正：{e(c["fix"])}</div>' if c["fix"] else "") + "</div>" for c in ep["cards"])
            body.append(f'<div class="ep"><p class="intent">{e(ep["intent"])}</p>{items}</div>')
        drops = "；".join(e(d["reason"]) for d in report.get("dropped", []) if d.get("reason"))
        old_list = "".join(f"<li>#{gid} {e(title or '')}</li>" for gid, title in old.get(day, []))
        parts.append(
            f'<details class="day"><summary>{day}<span>新 {len(cards)} 张 · 现在 {len(old.get(day, []))} 张'
            f'{" · 状态 " + e(report["status"]) if report["status"] != "complete" else ""}</span></summary>'
            + "".join(body)
            + (f'<p class="drop">没收：{drops}</p>' if drops else "")
            + (f'<div class="old">现在库里这天的卡<ul>{old_list}</ul></div>' if old_list else "")
            + "</details>")
    head = (f'<header><h1>GAP 库重新整理预览</h1><p class="lede">每天按意图切段、主 GAP 加伴随 GAP、按分类树归类。'
            f'点开某天，上面是新卡，下面是现在库里这一天的卡。确认后再替换。</p></header>'
            f'<div class="stat"><span><b>{totals["days"]}</b>天</span><span><b>{totals["new"]}</b>张新卡</span>'
            f'<span><b>{totals["old"]}</b>张现有卡</span><span><b>{totals["errors"]}</b>张说错卡</span>'
            f'<span><b>{totals["fixes"]}</b>处更正白天讲错</span></div>')
    return (f'<title>GAP 库重整预览</title><meta name="claude:viewport-fit-sides" content="cover">'
            f'<style>{STYLE}</style><div class="wrap">{head}{"".join(reversed(parts))}</div>')


def main():
    args = dict(a.removeprefix("--").split("=", 1) for a in sys.argv[1:] if "=" in a)
    if "data" in args:
        data_dir = Path(args["data"])
    else:
        from app.night_gap_scope import worker_settings
        _, data_dir, _ = worker_settings()
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(args["reports"]).glob("*.json"))]
    Path(args["out"]).write_text(render(reports, old_cards(data_dir / "app.db")), encoding="utf-8")
    print("wrote", args["out"], len(reports), "days")


if __name__ == "__main__":
    main()
