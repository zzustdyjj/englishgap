"""练手素材：服务器上放一份现成的资料（原声、切好的句子、备课笔记），每个账户第一次打开听力时自动拷一份进自己的库。

目录：<STORAGE_ROOT>/starter/listen/<key>/material.json + 里面列出的音频文件。
每个账户在自己的数据目录里记 starter.json（发过哪些 key），删掉的不会再发，以后新加的素材会补发。
"""
import json
import os
import shutil
import threading
import uuid
from datetime import datetime

from . import config
from .models import Material

_lock = threading.Lock()
FIELDS = ("title", "source_note", "link", "kind", "segments", "notes", "word_times", "listen")


def _root():
    return config.STORAGE_ROOT / "starter" / "listen"


def _place(src, uploads):
    """原文件链接（不行就拷）进这个账户的 uploads，换个新名字；返回新文件名。"""
    name = f"mat-{uuid.uuid4().hex}{src.suffix}"
    dst = uploads / name
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)
    return name


def provision(db) -> None:
    root = _root()
    if not root.is_dir():
        return
    with _lock:
        mark = config.DATA_DIR / "starter.json"
        try:
            done = set(json.loads(mark.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            done = set()
        todo = sorted(p for p in root.iterdir() if p.name not in done and (p / "material.json").is_file())
        if not todo:
            return
        uploads = config.UPLOAD_DIR
        uploads.mkdir(parents=True, exist_ok=True)
        for d in todo:
            try:
                spec = json.loads((d / "material.json").read_text(encoding="utf-8"))
                listen = dict(spec["listen"])
                listen["audio"] = _place(d / listen["audio"], uploads)
                chunks = [_place(d / c, uploads) for c in spec.get("audio_chunks") or []] or None
            except (OSError, ValueError, KeyError):
                continue
            now = datetime.now()
            fields = {k: spec.get(k) for k in FIELDS if k != "listen"}
            fields["segments"] = fields["segments"] or []
            fields["source_note"] = fields["source_note"] or ""
            fields["link"] = fields["link"] or ""
            db.add(Material(**fields, listen=listen, audio_chunks=chunks,
                            status="ready", created_at=now, updated_at=now))
            done.add(d.name)
        db.commit()
        mark.write_text(json.dumps(sorted(done)), encoding="utf-8")
