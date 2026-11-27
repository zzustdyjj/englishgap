"""Build Lee pronunciation lessons for a list of episodes, for the owner's acceptance preview on first001.

Usage (on the server, as the service user, with the channel's env loaded):
  python scripts/pronunciation_preview_batch.py episodes.json
episodes.json: [{"ep": 983, "bvid": "BV...", "audio": optional local file, "video": optional local file,
                 "skeleton": optional saved skeleton.json, "transcript": optional saved transcript.json}, ...]
Saved skeletons/transcripts/media are reused so nothing is downloaded or transcribed twice.
Writes <DATA_DIR>/pronunciation-daily/lee-feed-v1/preview.json (the phone's 验收 list) after every episode.
"""
import json
import shutil
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import lee_pronunciation as L, materials, tenant  # noqa: E402


def entry(item):
    view = L.authenticated_bili_data(f"https://api.bilibili.com/x/web-interface/view?bvid={item['bvid']}") or \
        materials._bili_get(f"https://api.bilibili.com/x/web-interface/view?bvid={item['bvid']}")["data"]
    return {"bvid": item["bvid"], "ep": item["ep"], "title": view["title"], "cover": view.get("pic", ""),
            "seconds": view.get("duration", 0), "published": view.get("pubdate", 0)}


def main(path):
    items = json.loads(Path(path).read_text())
    out = L.root() / "preview.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    listed = {row["bvid"]: row for row in L.read(out, [])}
    for item in sorted(items, key=lambda x: -x["ep"]):
        started = time.time()
        dest = L.folder(item["bvid"])
        dest.mkdir(parents=True, exist_ok=True)
        for key, name in (("skeleton", L.SKELETON), ("transcript", L.TRANSCRIPT)):
            if item.get(key) and not (dest / name).exists():
                shutil.copyfile(item[key], dest / name)
        row = listed.get(item["bvid"]) or entry(item)
        try:
            L.build({"bvid": item["bvid"]}, {k: item[k] for k in ("audio", "video") if item.get(k)})
            doc = L.read(dest / "original-v1.json", {})
            row.update(status=doc.get("status"), problems=doc.get("problems", []))
        except L.LessonNeedsReview as exc:
            row.update(status="needs_review", problems=[str(exc)])
        except Exception as exc:  # noqa: BLE001 - keep going, report it
            traceback.print_exc()
            row.update(status="failed", problems=[f"{type(exc).__name__}: {str(exc)[:200]}"])
        listed[item["bvid"]] = row
        L.write_json(out, sorted(listed.values(), key=lambda r: -r["ep"]))
        print(item["ep"], row["status"], round(time.time() - started, 1), "s", "; ".join(row["problems"])[:300], flush=True)


if __name__ == "__main__":
    with tenant.scope("owner"):
        main(sys.argv[1])
