"""长期记忆的编辑和版本恢复接口。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from .. import memory
from ..db import get_db
from ..models import MemoryVersion
from ..schemas import MemoryIn

router = APIRouter()


# ---------- 长期记忆 ----------

def _memory_key(key: str) -> str:
    if key not in memory.KEYS:
        raise HTTPException(404, "没有这份记忆")
    return key


@router.get("/api/memory")
def get_memory(db: Session = Depends(get_db)):
    """agent（Iris 的人设和教学原则）、profile_user（我写的画像）、profile_ai（AI 观察到的画像）。"""
    return {**{k: memory.get(db, k) for k in memory.KEYS}, "agent_default": memory.DEFAULT_AGENT}


@router.put("/api/memory/{key}")
def put_memory(key: str, body: MemoryIn, db: Session = Depends(get_db)):
    doc = memory.save(db, _memory_key(key), body.content)
    db.commit()
    return {"key": doc.key, "content": doc.content}


def _version_out(v: MemoryVersion) -> dict:
    return {"id": v.id, "key": v.key, "content": v.content, "source": v.source, "created_at": v.created_at.isoformat()}


@router.get("/api/memory/{key}/versions")
def memory_versions(key: str, db: Session = Depends(get_db)):
    return [_version_out(v) for v in memory.versions(db, _memory_key(key))]


@router.post("/api/memory/versions/{version_id}/restore")
def restore_memory(version_id: int, db: Session = Depends(get_db)):
    v = db.get(MemoryVersion, version_id)
    if v is None:
        raise HTTPException(404, "这个版本不存在")
    doc = memory.save(db, v.key, v.content, source="restore")
    db.commit()
    return {"key": doc.key, "content": doc.content}
