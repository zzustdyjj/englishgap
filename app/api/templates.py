"""导出模板的复制、编辑、导入和版本管理接口。"""
from datetime import datetime
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import config, llm, templating
from ..db import get_db
from ..models import Template, TemplateVersion
from ..prompts import TEMPLATE_DESIGN_SYSTEM, TEMPLATE_REVISE_SYSTEM
from ..schemas import TemplateCopy, TemplateUpdate, TemplateRevise
from ..uploads import temporary_image
from ..template_store import (template_out as _template_out, get_template as _get_template,
                             resolve_spec as _resolve_spec, save_version as _save_version)

router = APIRouter()


@router.get("/api/templates")
def list_templates(db: Session = Depends(get_db)):
    builtins = [{"id": k, "name": v["name"], "builtin": True, "spec": templating.normalize_spec(v["spec"])}
                for k, v in templating.BUILTIN_TEMPLATES.items()]
    mine = db.scalars(select(Template).order_by(Template.updated_at.desc())).all()
    return [_template_out(t) for t in mine] + builtins


@router.get("/api/templates/options")
def template_options():
    """编辑器用：可选的内容来源、样式、分组、排序。"""
    return {
        "fields": [{"id": k, "name": v[0], "kind": v[1]} for k, v in templating.FIELDS.items()],
        "styles": templating.STYLES,
        "groups": templating.GROUPS,
        "sorts": templating.SORTS,
    }


@router.post("/api/templates")
def copy_template(body: TemplateCopy, db: Session = Depends(get_db)):
    name, spec = _resolve_spec(db, body.source)
    t = Template(name=(body.name or f"{name}（我的）").strip()[:100], spec=spec)
    t.versions.append(TemplateVersion(spec=spec, note=f"复制自「{name}」"))
    db.add(t)
    db.commit()
    return _template_out(t)


@router.post("/api/templates/import")
def import_template(
    text: str = Form(""),
    name: str = Form(""),
    image: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    """给一份笔记样例（截图或文字），让 AI 照着设计模板。"""
    content: list[dict] = [{"type": "text", "text": f"用户的笔记样例或要求：\n{text.strip() or '（见截图）'}"}]
    with temporary_image(image) as path:
        if path is not None:
            # image_part 把文件转成内嵌数据；读取后即可释放样例，不属于学习资料。
            content.append(llm.image_part(path))
        elif not text.strip():
            raise HTTPException(400, "请粘贴一份笔记样例，或上传一张截图")
    system = TEMPLATE_DESIGN_SYSTEM.replace("{SCHEMA}", templating.schema_description())
    try:
        data = llm.parse_json(llm.complete([{"role": "system", "content": system}, {"role": "user", "content": content}]))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    spec = templating.normalize_spec(data.get("spec"))
    if not spec["blocks"]:
        raise HTTPException(502, "AI 没能从样例里设计出模板，换一张更清楚的截图，或用文字描述一下想要的格式")
    t = Template(name=(name.strip() or str(data.get("name") or "我的模板")).strip()[:100], spec=spec)
    t.versions.append(TemplateVersion(spec=spec, note="从样例导入"))
    db.add(t)
    db.commit()
    return {"template": _template_out(t), "notes": str(data.get("notes") or "")}


@router.put("/api/templates/{ref}")
def update_template(ref: str, body: TemplateUpdate, db: Session = Depends(get_db)):
    """改名，或手动调整模板（每次调整存一版）。"""
    t = _get_template(db, ref)
    if body.name is not None and body.name.strip():
        t.name = body.name.strip()[:100]
    if body.spec is not None:
        spec = templating.normalize_spec(body.spec)
        if spec != t.spec:
            _save_version(t, spec, body.note or "手动调整")
    t.updated_at = datetime.now()
    db.commit()
    return _template_out(t)


@router.post("/api/templates/{ref}/revise")
def revise_template(ref: str, body: TemplateRevise, db: Session = Depends(get_db)):
    """用一句话让 AI 改模板，改完存为新的一版。"""
    t = _get_template(db, ref)
    instruction = body.instruction.strip()
    if not instruction:
        raise HTTPException(400, "说说想怎么改")
    system = TEMPLATE_REVISE_SYSTEM.replace("{SCHEMA}", templating.schema_description())
    prompt = f"当前模板：\n{templating.spec_json(t.spec)}\n\n用户意见：{instruction}"
    try:
        data = llm.parse_json(llm.complete([{"role": "system", "content": system}, {"role": "user", "content": prompt}]))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    spec = templating.normalize_spec(data.get("spec"))
    summary = str(data.get("summary") or "").strip()
    changed = spec != t.spec and bool(spec["blocks"])
    if changed:
        _save_version(t, spec, f"AI 修改：{instruction}")
        db.commit()
    return {"template": _template_out(t), "summary": summary or ("已修改" if changed else "模板没有变化"), "changed": changed}


@router.get("/api/templates/{ref}/versions")
def template_versions(ref: str, db: Session = Depends(get_db)):
    t = _get_template(db, ref)
    return [{"id": v.id, "note": v.note, "created_at": v.created_at.isoformat(), "current": v.spec == t.spec}
            for v in reversed(t.versions)]


@router.post("/api/templates/{ref}/versions/{version_id}/restore")
def restore_template_version(ref: str, version_id: int, db: Session = Depends(get_db)):
    t = _get_template(db, ref)
    v = next((v for v in t.versions if v.id == version_id), None)
    if v is None:
        raise HTTPException(404, "版本不存在")
    _save_version(t, v.spec, f"退回到 {v.created_at:%m-%d %H:%M} 的版本（{v.note}）")
    db.commit()
    return _template_out(t)


@router.delete("/api/templates/{ref}")
def delete_template(ref: str, db: Session = Depends(get_db)):
    db.delete(_get_template(db, ref))
    db.commit()
    return {"ok": True}
