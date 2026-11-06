"""模板的查询、响应和版本写入；由调用者提交事务。"""
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy.orm import Session
from . import templating
from .models import Template, TemplateVersion


# ---------- 模板 ----------

def template_out(t: Template) -> dict:
    return {"id": str(t.id), "name": t.name, "builtin": False, "spec": t.spec,
            "updated_at": t.updated_at.isoformat(), "versions": len(t.versions)}


def get_template(db: Session, ref: str) -> Template:
    t = db.get(Template, int(ref)) if ref.isdigit() else None
    if t is None:
        raise HTTPException(404, "模板不存在（内置模板不能修改，请先复制一份）")
    return t


def resolve_spec(db: Session, ref: str) -> tuple[str, dict]:
    if ref in templating.BUILTIN_TEMPLATES:
        b = templating.BUILTIN_TEMPLATES[ref]
        return b["name"], templating.normalize_spec(b["spec"])
    t = get_template(db, ref)
    return t.name, templating.normalize_spec(t.spec)


def save_version(t: Template, spec: dict, note: str):
    t.spec = spec
    t.updated_at = datetime.now()
    t.versions.append(TemplateVersion(spec=spec, note=note))
