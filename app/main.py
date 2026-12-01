import asyncio
import base64
import hashlib
import json
import logging
import queue
import re
import threading
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, object_session


from . import (auth, clips, config, correct, daily, extract, gap_graph, gap_tree, llm, manage, markers, material_files, materials, memory, notes_xlsx, organize,
               record_all, review, schedule, taxonomy, templating, tts, voice, weave)
from .assets import frontend_build
from .tenant import ThreadPoolExecutor
from .db import SessionLocal, get_db, init_db
from .schemas import (AttachIn, ConversationIn, ConversationPatch, DeleteConversationsIn, DisputeIn, GapPatch,
                      LinkIn, MaterialPatch, UploadStartIn, MisheardIn, OpenerIn, SelfReviewIn, TTSIn, UnitMerge, UnitPatch)
from .serializers import message_out, gap_out, attempt_out, _image_url
from .api import memory as memory_api, templates as templates_api, trash as trash_api
from .api.grouped_review import router as grouped_review_router
from . import trash
from . import gap_discuss
from .template_store import resolve_spec as _resolve_spec
from .uploads import save_audio_chunks, save_images
from .models import Conversation, Encounter, Gap, Material, Message, RecordBatch, ReviewAttempt, Unit
from .prompts import (VIDEOS_RULES, WELCOME_SYSTEM, CHAT_SYSTEM, DISCUSS_OPENER, RECALL_OPENER, MATERIAL_CHAT_RULES, MATERIAL_DISCUSS_RULES,
                      TITLE_SYSTEM, SHORT_TITLE_SYSTEM, TRANSCRIBE_SYSTEM, VOICE_MODE_RULES,
                      LISTEN_MATERIAL_RULES)


# 对话只有一种：截图、打字、语音输入、资料随时混用；voice 表示切到了“语音对话”（回复会被读出来）
DEFAULT_TITLES = {"chat": "新对话", "voice": "语音对话", "screenshot": "截图提问", "text": "文字对话"}
MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 约 5 分钟 16kHz 录音
MAX_HISTORY_IMAGES = 2  # 每次只把最近几条带截图的消息的原图发给模型，更早的截图靠 AI 当时的回答
MAX_IMAGES_PER_MESSAGE = 3  # 一次最多引用 3 张截图

MAX_MATERIAL_IMAGE_BYTES = 10 * 1024 * 1024  # 图片资料每张上限（前端会先缩小到 2000 像素左右）
ALLOWED_IMAGE_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}

from . import accounts, tenant, voice_rollout, maintenance_rollout


def _initialize_learning():
    init_db()
    with SessionLocal() as db:
        trash.purge_expired(db)
        clips.remove_orphans(db)
        manage.remove_empty_conversations(db)
    organize.recover()


if config.ACCOUNTS_ENABLED:
    accounts.initialize()
    for identity in accounts.account_ids():
        with tenant.scope(identity):
            _initialize_learning()
else:
    _initialize_learning()
organize.start_nightly()
trash.start_cleanup()
app = FastAPI(title="Personal English Agent")
app.include_router(memory_api.router)
app.include_router(templates_api.router)
app.include_router(trash_api.router)
app.include_router(grouped_review_router)
from .api.practice import router as practice_router  # 练这句：标准示范（Google Chirp 3 HD）
app.include_router(practice_router)
from .api import pronunciation
app.include_router(pronunciation.router)
from .api import listen_lab  # 听力板块（独立试验）
app.include_router(listen_lab.router)
@app.get("/android-update")
def android_download(request: Request):
    pronunciation.require_preview(request)
    return pronunciation.android_preview()


# 带下载票的安装包地址：不用登录（系统浏览器里没有 App 的登录），票 10 分钟内有效
@app.get("/android-get/{ticket}/{name}")
def android_get(ticket: str, name: str):
    if not pronunciation.ticket_ok(ticket):
        raise HTTPException(404, "下载链接已过期，请回到 App 里重新点「检查更新」")
    return pronunciation.android_preview()


pronunciation.video_daily.start()
app.mount("/static", voice_rollout.VoiceStaticFiles(directory=config.BASE_DIR / "static"), name="static")
class ScopedUploads:
    async def __call__(self, scope, receive, send):
        await StaticFiles(directory=config.UPLOAD_DIR)(scope, receive, send)


app.mount("/uploads", ScopedUploads(), name="uploads")
if config.ACCOUNTS_ENABLED:
    app.include_router(accounts.router)


# ---------- 访问密码 ----------

LOGIN_PAGE = config.BASE_DIR / "static" / "login.html"  # 访问密码登录，见 auth.py


@app.middleware("http")
async def require_password(request: Request, call_next):
    path = request.url.path
    if config.ACCOUNTS_ENABLED:
        return await call_next(request)
    if auth.enabled() and path != "/login" and not path.startswith("/static/"):
        if not await run_in_threadpool(auth.valid, request.cookies.get(auth.COOKIE)):
            if path.startswith("/api/"):
                return JSONResponse({"detail": "请先登录"}, status_code=401)
            return RedirectResponse("/login", status_code=303)
    resp = await call_next(request)
    # 常见的浏览器安全头：不许别的网站用框架嵌入、不猜文件类型、跳到别的网站时不带完整地址
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")  # 土星页嵌在自己的首页里；别的网站仍然嵌不了
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    # 页面和前端代码每次都先问一下服务器有没有新版（没变时只回 304，很快）。
    # 不加的话手机 App 里的 WebView 会按自己的规则继续用旧缓存，部署了新版本也看不到
    if path in ("/", "/login") or path.startswith("/static/"):
        resp.headers.setdefault("Cache-Control", "no-cache")
    # 每次打开首页：浏览器里的登录凭证也续上一年（服务器那边在 auth.valid 里续）
    if path == "/" and auth.enabled() and (token := request.cookies.get(auth.COOKIE)):
        resp.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 24 * 3600, httponly=True, samesite="lax",
                        secure=_https(request))
    return resp


# 前端代码的版本：启动时按文件内容算一次。App 从后台切回来时比一下，变了就刷新页面
# （App 一直挂在后台的话，WebView 不会重新加载页面，部署了新版也看不到）
BUILD = frontend_build(config.BASE_DIR / "static")


@app.get("/api/version")
def version(request: Request):
    build = BUILD + '-voice-scope1-' + voice_rollout.release(getattr(request.state, 'account', None))
    return {"build": build + ("-daily-pron11" if pronunciation.enabled(request) else "")}


def _https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


@app.get("/login")
def login_page():
    return FileResponse(LOGIN_PAGE)


@app.post("/login")
async def login(request: Request, password: str = Form("")):
    if not auth.enabled():
        return RedirectResponse("/", status_code=303)
    ip = auth.client_ip(request)
    if wait := auth.locked_for(ip):
        return RedirectResponse(f"/login?locked={(wait + 59) // 60}", status_code=303)
    if not auth.check_password(password):
        auth.note_failure(ip)
        await asyncio.sleep(auth.FAIL_DELAY)  # 拖慢暴力猜密码
        return RedirectResponse("/login?error=1", status_code=303)
    auth.clear_failures(ip)
    token = await run_in_threadpool(auth.create_session, request.headers.get("user-agent", ""))
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_DAYS * 24 * 3600, httponly=True, samesite="lax",
                    secure=_https(request))
    return resp


@app.post("/api/logout")
def logout(request: Request, all_devices: bool = False):
    if config.ACCOUNTS_ENABLED:
        return accounts.logout(request)
    """退出登录；all_devices=true 时所有设备上的登录都作废（比如手机丢了）。"""
    n = auth.revoke_all() if all_devices else (auth.revoke(request.cookies.get(auth.COOKIE)) or 1)
    resp = JSONResponse({"ok": True, "revoked": n})
    resp.delete_cookie(auth.COOKIE)
    return resp


@app.get("/")
def index(request: Request):
    page = config.BASE_DIR / "static" / "index.html"
    if pronunciation.enabled(request):
        html = page.read_text(encoding="utf-8").replace(
            "</head>", '<link id="prompt-panels" rel="stylesheet" href="/static/prompt-panels.css?v=1"></head>'
        ).replace("</body>", '<script src="/api/pronunciation/reader.js"></script></body>')
        return HTMLResponse(html, headers={"Cache-Control": "private, no-store", "Vary": "Cookie"})
    return FileResponse(page)


@app.get("/api/status")
def status(request: Request, db: Session = Depends(get_db)):
    from . import omni_output
    from .tutor.features import FEATURES, feature_enabled
    return {
        "voice_release": voice_rollout.release(getattr(request.state, 'account', None)),
        "tutor_features": {name: feature_enabled(db, name) for name in sorted(FEATURES)},
        "model": config.LLM_MODEL,
        "voice_model": config.VOICE_MODEL,
        "realtime": bool(config.REALTIME_MODEL and config.REALTIME_API_URL),
        "realtime_model": config.REALTIME_MODEL or None,
        "unified_audio": omni_output.enabled(),
        "mock": llm.is_mock(),
        "tts": "server" if tts.enabled() else "browser",
        "auth": config.ACCOUNTS_ENABLED or auth.enabled(),
        "accounts": config.ACCOUNTS_ENABLED,
        "username": request.state.account["username"] if config.ACCOUNTS_ENABLED else None,
        "account_id": request.state.account["id"] if config.ACCOUNTS_ENABLED else None,
        # 练这句：入口先不开放，发音交给发音页面；代码和发音规则（app/flow_marks.py、app/api/practice.py）保留
        "practice": False,
    }


def _get_conv(db: Session, conv_id: int) -> Conversation:
    conv = db.get(Conversation, conv_id)
    if conv is None:
        raise HTTPException(404, "对话不存在")
    return conv


def _get_gap(db: Session, gap_id: int) -> Gap:
    gap = db.get(Gap, gap_id)
    if gap is None:
        raise HTTPException(404, "GAP 不存在")
    return gap


# ---------- 对话 ----------


@app.post("/api/conversations")
def create_conversation(body: ConversationIn | None = None, db: Session = Depends(get_db)):
    source = "voice" if body and body.source == "voice" else "chat"
    conv = Conversation(source=source, title=DEFAULT_TITLES[source])
    db.add(conv)
    if body and body.material_id:
        m = _attachable_material(db, body.material_id)
        conv.title, conv.auto_titled = m.title, True  # 标题就用资料名，不再让 AI 起
        db.flush()
        db.add(Message(conversation_id=conv.id, role="material", material_id=m.id, text=m.title,
                       material_mode=body.material_mode))
    db.commit()
    return {"id": conv.id, "title": conv.title, "source": conv.source}


@app.patch("/api/conversations/{conv_id}")
def update_conversation(conv_id: int, body: ConversationPatch, db: Session = Depends(get_db)):
    """切换语音对话 / 打字（下次打开回到这个方式），或改标题。"""
    conv = _get_conv(db, conv_id)
    if body.source:
        conv.source = body.source
    if body.title is not None and body.title.strip():
        conv.title, conv.auto_titled = body.title.strip()[:200], True
        conv.short_title, conv.short_title_n = conv.title[:40], USER_NAMED  # 用户自己起的名字，AI 不再改
    db.commit()
    return {"id": conv.id, "title": conv.title, "source": conv.source}


def _attachable_material(db: Session, material_id: int) -> Material:
    m = _get_material(db, material_id)
    if m.status == "failed":
        raise HTTPException(400, "这份资料处理出错了，先去资料页重试")
    return m


@app.post("/api/conversations/{conv_id}/materials")
def attach_material(conv_id: int, body: AttachIn, db: Session = Depends(get_db)):
    """在对话里附上一份资料；再次附上较早的资料，它就成为“最近附上的”（AI 能看到全文）。
    mode 是这次的用法：ask 我来问（答疑）| discuss 陪我聊（AI 主动围绕资料展开对话）。"""
    conv = _get_conv(db, conv_id)
    m = _attachable_material(db, body.material_id)
    last = next((x for x in reversed(conv.messages) if x.role == "material"), None)
    if last is not None and last.material_id == m.id and (last.material_mode or "ask") == body.mode:
        return message_out(last)
    msg = Message(conversation_id=conv.id, role="material", material_id=m.id, text=m.title, material_mode=body.mode)
    db.add(msg)
    db.commit()
    return message_out(msg)


@app.get("/api/conversations")
def list_conversations(q: str | None = None, db: Session = Depends(get_db)):
    """对话列表。还没说过一句话的对话（只开了个头、或只附了资料）不列出来：新对话发了消息才算数。"""
    spoken = select(Message.conversation_id).where(Message.role.in_(("user", "assistant")), Message.deleted_at.is_(None))
    stmt = select(Conversation).where(Conversation.id.in_(spoken))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(Conversation.title.like(like)
                          | Conversation.id.in_(select(Message.conversation_id).where(Message.text.like(like), Message.deleted_at.is_(None))))
    convs = db.scalars(stmt.order_by(Conversation.id.desc()).limit(100)).all()
    return [
        {
            "id": c.id,
            "title": c.title,
            "source": c.source,
            "created_at": c.created_at.isoformat(),
            "pending": extract.pending_count(c),
            # 对话里有什么：列表按内容显示图标
            "has_image": any(m.image_path for m in c.messages),
            "has_audio": any(m.audio_path and m.role == "user" for m in c.messages),
            "has_material": bool(c.material_id) or any(m.role == "material" for m in c.messages),
        }
        for c in convs
    ]


@app.get("/api/overview")
def overview(db: Session = Depends(get_db)):
    """侧边栏用：今天到期要复习几张。"""
    now = datetime.now()
    return {"due": sum(1 for g in db.scalars(select(Gap).where(Gap.status == "active")) if schedule.is_due(g, now))}


# ---------- 一天一个会话 ----------

@app.get("/api/today")
def today_session(prefer: int | None = None, db: Session = Depends(get_db)):
    """现在该接上的会话（凌晨 4 点为界）。prefer：今天在 App 里点开或新建的那个。"""
    return get_conversation(daily.today(db, prefer=prefer).id, db)


@app.post("/api/sessions")
def new_session(body: ConversationPatch | None = None, db: Session = Depends(get_db)):
    """新建一个会话（算在今天）。"""
    return get_conversation(daily.new_session(db, title=body.title if body else None).id, db)


@app.post("/api/gaps/{gap_id}/discuss")
def discuss_gap(gap_id: int, db: Session = Depends(get_db)):
    """GAP 库 / 图谱里点「继续聊」：开一段围绕这个 GAP 的新会话。"""
    return get_conversation(gap_discuss.start(db, _get_gap(db, gap_id)).id, db)


@app.get("/api/sessions")
def list_sessions(db: Session = Depends(get_db)):
    """历史对话：每个说过话的会话一条，最近说过话的在前。"""
    convs = db.scalars(select(Conversation).where(Conversation.id.in_(daily._spoken()))).all()
    active = daily.last_active(db, [c.id for c in convs])
    convs.sort(key=lambda c: active.get(c.id) or c.created_at, reverse=True)
    out = []
    backfill = 0
    for c in convs[:100]:
        day = daily.day_of(c)
        if not c.short_title and backfill < 10 and not llm.is_mock():  # 以前的会话还没有短名：后台补起，下次打开就有
            backfill += 1
            _schedule_short(c.id)
        out.append({"conversation_id": c.id, "day": day, "title": c.title, "date": daily.day_title(day), "short": c.short_title,
                    "named": c.title != daily.day_title(day) and not c.title.startswith(daily.day_title(day) + " ("),
                    "last_active": (active.get(c.id) or c.created_at).isoformat(),
                    "active_day": daily.day_key(active.get(c.id) or c.created_at),
                    "topic": _day_topic(db, [c.id])})
    return out


@app.post("/api/conversations/{conv_id}/end")
def end_session(conv_id: int, db: Session = Depends(get_db)):
    """用户确认结束：后台开始整理这段会话里新增的部分。同一天之后还能接着聊。"""
    conv = _get_conv(db, conv_id)
    return organize.start(conv.id)


@app.get("/api/conversations/{conv_id}/organize")
def organize_state(conv_id: int, db: Session = Depends(get_db)):
    return organize.state(_get_conv(db, conv_id))


def _day_summary(db: Session, day: str, convs: list[Conversation]) -> dict:
    ids = [c.id for c in convs]
    gap_count = db.scalar(select(func.count(func.distinct(Encounter.gap_id)))
                          .where(Encounter.conversation_id.in_(ids))) or 0
    pending = sum(extract.pending_count(c) for c in convs)
    if any(c.organize_status == "running" for c in convs):
        status = "running"
    elif any(c.organize_status == "failed" for c in convs):
        status = "failed"
    elif pending:
        status = "pending"
    else:
        status = "done"
    main = next((c for c in convs if c.day), convs[0])
    return {"day": day, "title": daily.day_title(day), "conversation_id": main.id, "gaps": gap_count,
            "topic": _day_topic(db, ids),
            "pending": pending, "status": status,
            "error": next((c.organize_error for c in convs if c.organize_status == "failed"), None)}


def _day_topic(db: Session, conv_ids: list[int]) -> str:
    """这天聊了什么（功能栏“历史对话”里显示）：整理过的取那天记下的前三个 GAP，还没整理的取第一句问话。"""
    names = db.scalars(select(Unit.display).join(Gap).join(Encounter).where(Encounter.conversation_id.in_(conv_ids))
                       .order_by(Encounter.id).limit(12)).all()
    names = list(dict.fromkeys(names))[:3]
    if names:
        return " · ".join(names)
    first = db.scalar(select(Message.text).where(Message.conversation_id.in_(conv_ids), Message.role == "user",
                                                 Message.text != "", Message.deleted_at.is_(None)).order_by(Message.id).limit(1))
    return re.sub(r"\s+", " ", first or "").strip()[:40]


def _days(db: Session, month: str | None = None) -> list[dict]:
    """按天汇总所有聊过的会话（包括旧版的普通对话，按创建时间归到某天）。"""
    spoken = select(Message.conversation_id).where(Message.role.in_(("user", "assistant")), Message.deleted_at.is_(None))
    by_day: dict[str, list[Conversation]] = {}
    for c in db.scalars(select(Conversation).where(Conversation.id.in_(spoken)).order_by(Conversation.id)):
        d = daily.day_of(c)
        if month is None or d.startswith(month):
            by_day.setdefault(d, []).append(c)
    return [_day_summary(db, d, convs) for d, convs in sorted(by_day.items(), reverse=True)]


@app.get("/api/library/calendar")
def library_calendar(month: str | None = None, db: Session = Depends(get_db)):
    """库状态日历：每天整理出几个 GAP；done 绿色（已入库）、pending / failed 红色（还没整理或整理失败）、running 整理中。"""
    month = month or daily.day_key()[:7]
    return {"month": month, "today": daily.day_key(), "days": _days(db, month)}


@app.get("/api/days")
def list_days(db: Session = Depends(get_db)):
    """历史：按天列出聊过的会话，最近的在前。往天的只能查看。"""
    return _days(db)


@app.post("/api/days/{day}/organize")
def organize_day(day: str, db: Session = Depends(get_db)):
    """日历上点红色的一天重试：整理这一天还没整理的会话。"""
    started = []
    for c in db.scalars(select(Conversation)):
        if daily.day_of(c) == day and extract.pending_count(c):
            started.append(organize.start(c.id))
    return {"started": len(started)}


@app.get("/api/conversations/{conv_id}")
def get_conversation(conv_id: int, db: Session = Depends(get_db)):
    conv = _get_conv(db, conv_id)
    return {
        "id": conv.id,
        "title": conv.title,
        "source": conv.source,
        "day": conv.day,
        "today": conv.day == daily.day_key(),
        "organize": organize.state(conv),
        "messages": [message_out(m) for m in conv.messages],
        "batches": _batches_out(db, conv),
        # 挂着的资料，按附上的先后；最后一份是“最近附上的”
        "materials": [{"id": m.id, "title": m.title, "status": m.status}
                      for m in materials.conversation_materials(db, conv)],
    }


def _batches_out(db: Session, conv: Conversation) -> list[dict]:
    batches = db.scalars(select(RecordBatch).where(RecordBatch.conversation_id == conv.id).order_by(RecordBatch.id)).all()
    return [
        {
            "id": b.id,
            "created_at": b.created_at.isoformat(),
            "results": b.results or [],
            # 只能撤销最近一次；升级前的老记录没有进度快照，不能撤销
            "undoable": b is batches[-1] and b.before is not None,
        }
        for b in batches
    ]


@app.get("/api/tutor/coaching")
def coaching_state(db: Session = Depends(get_db)):
    from .tutor import coaching
    if not coaching.enabled():
        raise HTTPException(404, "Not found")
    return coaching.estimate(coaching.records(db))


@app.post("/api/conversations/{conv_id}/messages")
def send_message(
    conv_id: int,
    text: str = Form(""),
    image: UploadFile | None = File(None),
    check: bool = Form(True),
    db: Session = Depends(get_db),
):
    conv = _get_conv(db, conv_id)
    context = _last_ai_text(conv)
    user_msg = _add_user_message(db, conv, text, image)
    db.flush()
    f_corr = _pool.submit(correct.check, user_msg.text if check else None, context)
    from . import omni_output
    native_path = None
    try:
        from .tutor.coaching import begin_context
        coaching_ctx = begin_context(conv.id, user_msg)
        history = _chat_history(conv, tutor_context=coaching_ctx)
        if omni_output.enabled(): reply,native_path = omni_output.collect(history)
        else: reply = llm.complete(history)
    except (llm.LLMError,omni_output.OutputError) as e:
        db.rollback()
        raise HTTPException(502, str(e))

    user_msg.correction = f_corr.result()
    ai_msg = Message(conversation_id=conv.id, role="assistant", text=reply, audio_path=native_path)
    db.add(ai_msg)
    db.commit()
    _schedule_title(conv)
    from .tutor.coaching_observer import schedule
    schedule(user_msg.id, ai_msg.id, ctx=coaching_ctx)
    return {"user": message_out(user_msg), "assistant": message_out(ai_msg)}


def _last_ai_text(conv: Conversation) -> str | None:
    """纠错时给模型看的上下文：AI 上一句话。"""
    return next((m.text for m in reversed(conv.messages) if m.role == "assistant"), None)


def _correction_of(f) -> dict | None:
    try:
        return f.result(timeout=20)
    except Exception:  # noqa: BLE001  纠错失败或太慢都不影响对话
        return None


def _save_images(images: list[UploadFile | None]) -> list[str]:
    return save_images(images, limit=MAX_IMAGES_PER_MESSAGE)


def _material_ids(db: Session, raw: str) -> list[int]:
    """@ 的资料：逗号分隔的 id；只认处理好了的，最多 5 份。"""
    ids = []
    for part in (raw or "").split(","):
        if part.strip().isdigit() and int(part) not in ids:
            ids.append(int(part))
    if len(ids) > 5:
        raise HTTPException(400, "一次最多 @ 5 份资料")
    for mid in ids:
        mat = db.get(Material, mid)
        if mat is None:
            raise HTTPException(400, "有一份资料已经被删除了")
        if mat.status != "ready":
            raise HTTPException(400, f"「{mat.title}」还没处理好")
    return ids


def _add_user_message(db: Session, conv: Conversation, text: str, image: UploadFile | None,
                      audio_path: str | None = None, more: list[UploadFile] | None = None,
                      material_refs: list[int] | None = None) -> Message:
    """more：同一条消息里另外的截图（一次最多 3 张，第一张放 image_path）。material_refs：这句 @ 的资料。"""
    text = text.strip()
    paths = _save_images([image, *(more or [])])
    if not text and not paths and not audio_path and not material_refs:
        raise HTTPException(400, "请输入问题或选择截图")
    user_msg = Message(conversation_id=conv.id, role="user", text=text, image_path=paths[0] if paths else None,
                       more_images=paths[1:] or None, audio_path=audio_path, material_refs=material_refs or None)
    conv.messages.append(user_msg)  # 同时放进已加载的消息列表，组装上下文时才包含这一条
    _set_title(conv, text)
    return user_msg


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post("/api/conversations/{conv_id}/call-input")
def save_call_input(conv_id: int, text: str = Form(""), images: list[UploadFile] | None = File(None),
                    materials: str = Form(""), db: Session = Depends(get_db)):
    """通话中带截图或 @ 资料：先把这句存成用户消息，前端再让通话会话（按 message_id）发进这通电话、由通话里的 Iris 回答。"""
    conv = _get_conv(db, conv_id)
    refs = _material_ids(db, materials)
    if not images and not refs:
        raise HTTPException(400, "请选择截图")
    user_msg = _add_user_message(db, conv, text, None, more=images, material_refs=refs)
    db.commit()
    return {"message": message_out(user_msg)}


@app.post("/api/conversations/{conv_id}/messages/stream")
def send_message_stream(
    conv_id: int,
    text: str = Form(""),
    image: UploadFile | None = File(None),
    images: list[UploadFile] | None = File(None),  # 一次引用几张截图（最多 3 张，和 image 合在一起算）
    audio: UploadFile | None = File(None),
    check: bool = Form(True),  # 点改正自动发出的追问不用再纠错
    pos: float | None = Form(None),  # 精听时进度条停在哪（秒）
    listen: str | None = Form(None),  # 视频窗：open:资料号 展开 | mini:资料号 收起成细条 | 不发 = 关了
    in_call: bool = Form(False, alias="voice"),  # 通话中发的（带截图、或通话还没连上）：用实时模型出原声；不在通话时用文字模型
    materials: str = Form(""),  # 这句 @ 的资料 id，逗号分隔
    db: Session = Depends(get_db),
):
    """发一条消息（文字、截图、语音输入可以一起发），回复边生成边返回（Server-Sent Events）。
    语音输入：模型直接听原声回答（照常是文字回复），同时转写成文字存进消息。
    事件：user（已保存的用户消息）→ 若干 delta（回复片段）→ transcript（语音转写，可能在 delta 之间）
    → done（已保存的回复）；出错时为 error。"""
    conv = _get_conv(db, conv_id)
    context = _last_ai_text(conv)
    from . import omni_output
    if omni_output.enabled():
        if audio is not None and audio.filename:
            raise HTTPException(400, '请先将录音转成文字，再确认发送')
        user_msg = _add_user_message(db, conv, text, image, more=images, material_refs=_material_ids(db, materials))
        db.commit()
        # 重做后的对话：人设 + 关于我（我写的）+ 这个对话的全部原话（一条条消息），不叠其他规则
        from . import chat_context
        history = chat_context.for_message(db, _get_conv(db, conv_id))
        if user_msg.images:  # 发了图：后台记一段描述，以后打字、通话都用得上
            _pool.submit(chat_context.describe_images, user_msg.id)
        return StreamingResponse(omni_output.message_events(sys.modules[__name__],conv_id,user_msg.id,history,check,voice_reply=in_call),
                                 media_type='text/event-stream',headers={'Cache-Control':'no-cache'})
    audio_path = _save_wav(audio) if audio is not None and audio.filename else None
    user_msg = _add_user_message(db, conv, text, image, audio_path, more=images, material_refs=_material_ids(db, materials))
    db.commit()
    listen_now = _listen_state(listen, pos)
    from .tutor.coaching import begin_context
    coaching_ctx = begin_context(conv.id, user_msg)
    history = _chat_history(conv, live_audio_id=user_msg.id if audio_path else None, listen_pos=pos, listen=listen_now, tutor_context=coaching_ctx)
    user_out, user_id, typed = message_out(user_msg), user_msg.id, user_msg.text
    f_text = _pool.submit(llm.complete, _transcribe_messages(audio_path), config.VOICE_MODEL) if audio_path else None
    model = config.VOICE_MODEL if audio_path else None

    def transcript_of() -> str:
        try:
            return f_text.result().strip()
        except llm.LLMError:
            return ""  # 没转写出来不影响回答；记录时模型还会听原声

    def full_text() -> str:
        heard = transcript_of() if f_text is not None else ""
        return f"{typed}\n{heard}" if typed and heard else typed or heard

    # 纠错：文字直接查；语音输入等转写出来再查（查的是存进消息的完整文字），语音里的中文也换成英文
    voice_in = f_text is not None and not typed
    f_corr = _pool.submit(lambda: (lambda t: (t, correct.check(t, context, voice_in) if check else None))(full_text()))

    voice_only = f_text is not None and not typed and not user_msg.images

    def events():
        yield _sse({"type": "user", "message": user_out})
        parts: list[str] = []
        finished = False
        heard = None
        fixed = None  # (完整文字, 改正)，发给前端后记下
        deltas = _in_background(llm.stream(history, model)) if voice_only else llm.stream(history, model)
        if voice_only:  # 回答已经在后台生成；先等原话转写，没人说话就撤回这条消息
            try:
                heard, failed = f_text.result().strip(), False
            except llm.LLMError:
                heard, failed = "", True  # 没转写出来不影响回答；记录时模型还会听原声
            if not failed and voice.is_no_speech(heard):
                deltas.close()
                with SessionLocal() as s:
                    s.query(Message).filter(Message.id == user_id).delete()
                    s.commit()
                (config.UPLOAD_DIR / audio_path).unlink(missing_ok=True)
                yield _sse({"type": "error", "detail": voice.NO_SPEECH})
                return
            yield _sse({"type": "transcript", "text": heard})
        try:
            for delta in deltas:
                if f_text is not None and heard is None and f_text.done():
                    heard = transcript_of()
                    yield _sse({"type": "transcript", "text": heard})
                if fixed is None and f_corr.done():  # 纠错先出来了（语音输入时它已等到转写）
                    fixed = _correction_of(f_corr) or (None, None)
                    if fixed[1]:
                        yield _sse({"type": "correction", "text": fixed[0], "correction": fixed[1]})
                parts.append(delta)
                yield _sse({"type": "delta", "text": delta})
            finished = True
        except llm.LLMError as e:
            yield _sse({"type": "error", "detail": str(e)})
        finally:
            late = f_text is not None and heard is None
            if late:
                heard = transcript_of()
            # 回答写完了纠错还没出来：先把回答收尾发出去，纠错之后单独补发，不让它拖住回答
            late_fix = fixed is None and (finished or parts)
            saved_text = None
            # 自己开会话：请求作用域的会话此时可能已关闭
            with SessionLocal() as s:
                reply = "".join(parts).strip()
                if finished or reply:  # 中途断开时保存已生成的部分
                    conv2 = s.get(Conversation, conv_id)
                    user = s.get(Message, user_id)
                    if heard:
                        user.text = f"{typed}\n{heard}" if typed else heard
                        _set_title(conv2, user.text)
                    if fixed and fixed[0] == user.text:
                        user.correction = fixed[1]
                    saved_text = user.text
                    if finished:
                        reply = _listen_fixup(user.text, reply, listen_now, s)
                    ai_msg = Message(conversation_id=conv_id, role="assistant", text=reply)
                    s.add(ai_msg)
                    s.flush()
                    from .gap_learning.opportunities import complete_turn
                    complete_turn(s, user_id, ai_msg.id)
                    s.commit()
                    _schedule_title(conv2)
                    if finished:
                        from .tutor.coaching_observer import schedule
                        schedule(user_id, ai_msg.id, ctx=coaching_ctx)
                    done = _sse({"type": "done", "message": message_out(ai_msg)})
                else:  # 一个字都没生成：撤回这条用户消息，前端可以重试
                    from .gap_learning.opportunities import complete_turn
                    complete_turn(s, user_id, None)
                    s.query(Message).filter(Message.id == user_id).delete()
                    s.commit()
                    done = None
        if late:
            yield _sse({"type": "transcript", "text": heard})
        if done:
            yield done
        if late_fix and done:  # 回答已经发完，再等纠错（最多 20 秒）
            fixed = _correction_of(f_corr) or (None, None)
            if fixed[1] and fixed[0] == saved_text:
                with SessionLocal() as s:
                    if (user := s.get(Message, user_id)) is not None:
                        user.correction = fixed[1]
                        s.commit()
                yield _sse({"type": "correction", "text": fixed[0], "correction": fixed[1]})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def _generate_title(conv_id: int):
    """用第一轮对话让 AI 起一个简短标题。失败就保留原标题。"""
    with SessionLocal() as s:
        conv = s.get(Conversation, conv_id)
        if conv is None or conv.auto_titled:
            return
        user = next((m for m in conv.messages if m.role == "user"), None)
        reply = next((m for m in conv.messages if m.role == "assistant"), None)
        if user is None or reply is None:
            return
        prompt = f"用户：{user.text or '（发来一张截图）'}\nAI：{reply.text[:600]}"
        try:
            title = llm.complete([{"role": "system", "content": TITLE_SYSTEM}, {"role": "user", "content": prompt}])
        except llm.LLMError:
            return
        title = title.strip().strip("\"“”「」《》。.").splitlines()[0][:30] if title.strip() else ""
        if title:
            conv.title = title
            conv.auto_titled = True
            s.commit()


SHORT_TITLE_AGAIN = 8  # 聊到第几句时按更完整的内容再起一次短名（开头几句常常只是寒暄）
USER_NAMED = 1_000_000


def _short_due(user_count: int, conv: Conversation) -> bool:
    if user_count < 1:
        return False
    if not conv.short_title:
        return True
    return conv.short_title_n < SHORT_TITLE_AGAIN <= user_count


def _short_title(text: str) -> str:
    """模型回的短名：去掉引号标点，取第一行；还是太长就截到 10 个“字”（英文按单词算）。"""
    line = (text or "").strip().splitlines()[0] if (text or "").strip() else ""
    line = re.sub(r"^[\"“”「」《》'‘’]+|[\"“”「」《》'‘’。.!！?？]+$", "", line.strip()).strip()
    tokens = re.findall(r"[A-Za-z0-9'’-]+|\S", line)
    if len(tokens) > 10:
        line = "".join(t if not re.match(r"[A-Za-z0-9]", t) else f" {t} " for t in tokens[:10])
        line = re.sub(r"\s+", " ", line).strip()
    if len(line) > 40:  # 存得下的长度：英文在词边界截
        cut = line[:41].rsplit(" ", 1)[0] if " " in line[:41] else line[:40]
        line = cut.strip()
    return line


def _generate_short(conv_id: int):
    """给一段会话起历史列表里的短名。失败就算了，列表会先用话题顶上。"""
    with SessionLocal() as s:
        conv = s.get(Conversation, conv_id)
        if conv is None:
            return
        talk = [m for m in conv.messages if m.role in ("user", "assistant") and m.deleted_at is None and (m.text or "").strip()]
        users = sum(m.role == "user" for m in talk)
        if not _short_due(users, conv):
            return
        picked = talk[:12] + (talk[-6:] if len(talk) > 18 else talk[12:18])
        lines = "\n".join(f"{'学习者' if m.role == 'user' else 'AI'}：{markers.strip(m.text).strip()[:160]}" for m in picked)
        try:
            name = _short_title(llm.complete([{"role": "system", "content": SHORT_TITLE_SYSTEM}, {"role": "user", "content": lines}]))
        except llm.LLMError:
            return
        s.refresh(conv)
        if name and conv.short_title_n < USER_NAMED:
            conv.short_title, conv.short_title_n = name, users
            s.commit()


def _schedule_short(conv_id: int):
    _pool.submit(_generate_short, conv_id)


def _schedule_title(conv: Conversation):
    """每轮对话保存后：起标题、历史列表里的短名。（长对话压缩已去掉：上下文不做任何控制，2026-11-28）"""
    # 演示模式不起标题（假数据没有意义，也让测试结果稳定）
    if not conv.auto_titled and not llm.is_mock():
        _pool.submit(_generate_title, conv.id)
    if conv.short_title_n < USER_NAMED and not llm.is_mock():
        users = sum(m.role == "user" and m.deleted_at is None for m in conv.messages)
        if _short_due(users, conv):
            _schedule_short(conv.id)


def _set_title(conv: Conversation, text: str):
    if conv.title in DEFAULT_TITLES.values() and text:
        conv.title = text[:30]


WELCOME_AFTER = timedelta(hours=1)  # 离开多久再回来，Iris 才打招呼


@app.post("/api/today/welcome")
def today_welcome(prefer: int | None = None, db: Session = Depends(get_db)):
    """隔了一阵回到 app：Iris 用一两句话欢迎回来、提一下上次聊到哪。存成一条 AI 消息（之后的对话接得上）。
    今天还没聊过、刚离开没多久、上一句已经是招呼，都不打。"""
    conv = daily.today(db, prefer=prefer)
    talk = [m for m in conv.messages if m.role in ("user", "assistant")]
    if not talk or talk[-1].kind == "welcome" or datetime.now() - talk[-1].created_at < WELCOME_AFTER:
        return {"message": None}
    away = int((datetime.now() - talk[-1].created_at).total_seconds() // 60)
    lines = "\n".join(f"{'学生' if m.role == 'user' else 'Iris'}：{markers.strip(m.text)[:300]}" for m in talk[-12:])
    from . import omni_output
    native_path = None
    try:
        history = [{"role": "system", "content": WELCOME_SYSTEM},
                   {"role": "user", "content": f"他离开了约 {away} 分钟。今天最近的对话：\n{lines}"}]
        if omni_output.enabled(): text,native_path = omni_output.collect(history)
        else: text = llm.complete(history).strip()
    except (llm.LLMError,omni_output.OutputError):
        return {"message": None}
    text = markers.strip(text)
    if not text:
        return {"message": None}
    msg = Message(conversation_id=conv.id, role="assistant", text=text, kind="welcome",audio_path=native_path)
    db.add(msg)
    db.commit()
    return {"message": message_out(msg)}


LISTEN_WINDOW = 60  # 精听：停下位置前后各给多少秒的原文
RECENT_VIDEO_DAYS = 7  # Iris 能帮你重新打开最近几天精听过的视频


def _listen_state(raw: str | None, pos: float | None) -> tuple[str, int | None] | None:
    """前端的视频窗：("open", 资料号) 展开着 | ("mini", 资料号) 收起成细条 | None 关了。
    老版本前端只发 pos：有 pos 就当展开着（资料号按最近附上的那份）。"""
    if raw:
        mode, _, mid = raw.partition(":")
        if mode in ("open", "mini") and mid.isdigit():
            return mode, int(mid)
    return ("open", None) if pos is not None else None


COLLAPSE_INTENT = re.compile(r"先收起|收起来|收一下|待会儿?再听|先不听|先聊(点)?别的|先关(一下)?视频")
LISTEN_MARKERS = {"listen_mini", "listen_open", "close_listen", "resume"}


OPEN_INTENT = re.compile(r"打开|接着听|继续听|回顾|再听|重听|调出来")


def _match_video(db: Session, text: str) -> int | None:
    """按用户说的主题找最近听过的视频：中文两两相邻的字、英文单词，在标题和概要里出现得最多的那个。
    只有一个明显最像时才算（并列、都对不上就不猜）。"""
    def grams(s: str) -> set[str]:
        s = s.lower()
        han = re.sub(r"[^\u4e00-\u9fff]", " ", s)
        return ({han[i:i + 2] for i in range(len(han) - 1) if " " not in han[i:i + 2]}
                | set(re.findall(r"[a-z]{3,}", s)))
    want = grams(text) - {"视频", "那个", "打开", "一下", "回顾", "接着", "听力", "我想", "刚才", "今天", "昨天"}
    scored = sorted(((len(want & grams(f"{m.title} {_video_summary(m, 200)}")), m.id) for m in _recent_videos(db)), reverse=True)
    if not scored or scored[0][0] == 0 or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None
    return scored[0][1]


def _listen_fixup(user_text: str, reply: str, listen: tuple[str, int | None] | None, db: Session | None = None) -> str:
    """Iris 偶尔说了“好，先收起来”却没写 [收起视频]、说了“打开了”却没写 [打开视频]，或者只写了暗号一句话没说：
    按用户的话补上。"""
    kinds = {m["kind"] for m in markers.parse(reply)}
    if (db is not None and OPEN_INTENT.search(user_text or "") and "打开" in reply
            and not kinds & {"listen_open", "resume", "listen_mini", "close_listen"}):
        mid = listen[1] if listen and listen[0] == "mini" and "接着" in user_text else _match_video(db, user_text)
        if mid:
            reply = f"[打开视频:{mid}] {reply}"
            kinds.add("listen_open")
    if (listen and listen[0] == "open" and COLLAPSE_INTENT.search(user_text or "")
            and not kinds & {"listen_mini", "close_listen"}):
        reply = f"{reply.rstrip()} [收起视频]"
        kinds.add("listen_mini")
    if not markers.strip(reply) and kinds & LISTEN_MARKERS:
        say = "好，接着听。" if kinds & {"resume", "listen_open"} else "好。"
        reply = f"{say} {reply}"
    return reply


def _recent_videos(db: Session) -> list[Material]:
    since = datetime.now() - timedelta(days=RECENT_VIDEO_DAYS)
    return db.scalars(select(Material).where(Material.listen.is_not(None), Material.created_at >= since)
                      .order_by(Material.created_at.desc()).limit(12)).all()


def _video_summary(m: Material, n: int = 60) -> str:
    """一句话讲的是什么（备课笔记的概要）：标题常常和内容关系不大，靠它按主题对上是哪个视频。"""
    s = re.sub(r"\s+", " ", ((m.notes or {}).get("summary") or "")).strip()
    return s if len(s) <= n else s[:n] + "…"


def _videos_block(db: Session, mini_id: int | None) -> str:
    """最近 7 天精听过的视频：Iris 据此帮你打开、接着听。"""
    mats = _recent_videos(db)
    if not mats:
        return ""
    lines = "\n".join(f"- 编号 {m.id}《{m.title}》（{m.created_at.month}月{m.created_at.day}日）"
                      + (f"讲的是：{s}" if (s := _video_summary(m)) else "")
                      + ("（今天在听，现在收起着）" if m.id == mini_id else "") for m in mats)
    return VIDEOS_RULES.format(lines=lines)


@app.get("/api/listen/recent")
def recent_videos(db: Session = Depends(get_db)):
    """＋ 里的“听过的视频”：最近 7 天精听过的，今天的在前。"""
    today = daily.day_key()
    return [{"id": m.id, "title": m.title, "summary": _video_summary(m, 40), "today": daily.day_key(m.created_at) == today,
             "date": f"{m.created_at.month}月{m.created_at.day}日", "duration": (m.listen or {}).get("duration")}
            for m in _recent_videos(db)]


def _listen_block(m: Material, pos: float | None) -> str:
    """精听资料：停下位置附近的原文（句号、起止秒），最可能问的几句再给英文词的时间。"""
    out = [LISTEN_MATERIAL_RULES.format(title=m.title)]
    if notes := materials.notes_text(m):
        out.append(f"\n\n备课笔记：\n{notes}")
    sents = (m.listen or {}).get("sentences") or []
    line = lambda s: f"{s['i']}. [{s['s']:.1f}–{s['e']:.1f}] {s['text']}"  # noqa: E731
    if pos is None:
        out.append("\n\n他这次没在进度条上停下（没有播放位置）。按他说的内容找到相关的句子再回答；需要时可以放原声。\n原文（节选）：\n"
                   + "\n".join(line(s) for s in sents[:60]))
        return "".join(out)
    idx = 0
    for k, s in enumerate(sents):
        if s["s"] <= pos + 0.3:
            idx = k
    near = [s for s in sents if pos - LISTEN_WINDOW <= s["s"] <= pos + LISTEN_WINDOW / 3]
    out.append(f"\n\n他停在 {pos:.1f} 秒，正在听 / 刚听完第 {sents[idx]['i']} 句（总长 {m.listen.get('duration', 0):.0f} 秒）。\n"
               "附近的原文（句号. [起–止秒] 原文）：\n" + "\n".join(line(s) for s in near))
    focus = []
    for k in (idx, idx - 1, idx + 1):
        if 0 <= k < len(sents):
            eng = [w for w in sents[k]["w"] if re.search(r"[A-Za-z]", w[2])]
            if eng:
                focus.append(f"第 {sents[k]['i']} 句的英文词时间：" + " · ".join(f"{w[2]} {w[0]:.2f}-{w[1]:.2f}" for w in eng))
    if focus:
        out.append("\n\n" + "\n".join(focus))
    return "".join(out)


def _materials_context(conv: Conversation, listen_pos: float | None = None,
                       listen: tuple[str, int | None] | None = None) -> str:
    """对话挂着的资料：最近附上的那份给备课笔记和原文全文，更早的只给备课笔记（省费用）。
    视频窗展开着（在精听）：只给那份视频停下位置附近的原文和词级时间（30 分钟的全文太长，也用不上）。
    收起着、关了：精听视频不放原文，只告诉 Iris 最近听过哪些（他想接着听、回顾时她能打开）。"""
    db = object_session(conv)
    if db is None:
        return ""
    mats = materials.conversation_materials(db, conv)
    if listen and listen[0] == "open":
        m = db.get(Material, listen[1]) if listen[1] else next((x for x in reversed(mats) if x.listen), None)
        if m is not None and m.listen:
            return _listen_block(m, listen_pos)
    videos = _videos_block(db, listen[1] if listen and listen[0] == "mini" else None)
    last = next((x for x in reversed(conv.messages) if x.role == "material" and x.material_mode != "listen"), None)
    mats = [m for m in mats if not m.listen]
    if not mats:
        return videos
    out = [MATERIAL_DISCUSS_RULES if last is not None and last.material_mode == "discuss" else MATERIAL_CHAT_RULES]
    for m in mats:
        latest = m is mats[-1]
        notes = materials.notes_text(m) or "（还在备课，暂时没有笔记）"
        out.append(f"\n\n### 资料《{m.title}》{'（最近附上的）' if latest else '（较早附上的，只有备课笔记）'}\n"
                   f"来源：{m.source_note or '未填写'}\n备课笔记：\n{notes}")
        if latest:
            text = materials.full_text(m) if m.segments else "（还在转写，暂时没有原文）"
            out.append(f"\n原文：\n{text}")
    return "".join(out) + videos


REVIEW_INTENT = re.compile(r"考考我|复习|测测我|quiz me|test me|review", re.I)
MAX_DRILL = 10


def _drill_block(db: Session, conv: Conversation, live: bool = False) -> str:
    """“今天可以复习的”：用户说“考考我”时 Iris 按顺序问。平时只给题目不给答案（免得聊天时说漏），
    开始复习后（Iris 上一句问了 [复习:编号]，或用户刚说了要复习）才附上答案，用来判断对错、给提示。"""
    active = db.scalars(select(Gap).join(Unit).where(Gap.status == "active", Unit.ignored.is_(False))).all()
    picked = schedule.pick(active, limit=MAX_DRILL)
    talk = [m for m in conv.messages if m.role in ("user", "assistant")]
    last_ai = next((m for m in reversed(talk) if m.role == "assistant"), None)
    asked = [db.get(Gap, i) for i in markers.review_ids(last_ai.text if last_ai else "")]
    drilling = bool(asked) or any(REVIEW_INTENT.search(m.text or "") for m in talk[-2:] if m.role == "user")
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        from .gap_learning.opportunities import PRACTICE, DECLINE
        from .gap_learning.models import ReviewOpportunity
        last_user=next((m for m in reversed(talk) if m.role=='user'),None)
        if last_user and re.search(r'(这个|这句|这个词|that|this).*?(练|practi)|练一下',last_user.text or '',re.I):
            # A request to practise the current explanation must not be hijacked
            # by the unrelated due-card queue.
            return ''
        explicit=bool(last_user and PRACTICE.search(last_user.text or '') and not DECLINE.search(last_user.text or ''))
        incidental=bool(last_ai and db.scalar(select(ReviewOpportunity.id).where(ReviewOpportunity.output_id==last_ai.id)))
        drilling=explicit or (bool(asked) and not incidental and not (last_user and DECLINE.search(last_user.text or '')))
        if not drilling:
            return ''
    for g in asked:  # 正在问的那条一定要在单子里（带答案）
        if g is not None and g not in picked:
            picked.insert(0, g)
    if not picked:
        return "\n\n## 今天可以复习的\n今天没有到期要复习的。用户说“考考我”时，告诉他今天的都复习完了，可以接着聊。"
    lines = []
    for g in picked:
        enc = g.encounters[-1] if g.encounters else None
        category = g.category or taxonomy.guess_category(g.unit.unit_type, g.gap_type)
        label = g.label or taxonomy.guess_label(g.gap_type)
        line = f"- 编号 {g.id} [{category}·{label}] 题目：{g.recall_question or g.unit.display}"
        if drilling or live:
            answer = re.sub(r"\s+", " ", f"{g.unit.display}；{g.answer}").strip()[:160]
            line += f" | 答案：{answer}"
            if enc and enc.attempts:
                line += f" | 当时的说法：{enc.attempts[-1]['text'][:80]}"
        if enc and (enc.clip_path or enc.audio_path) and category == "听力":
            line += " | 有原音：问的时候写 [播放:编号]"
        lines.append(line)
    note = ("现在正在专门复习：按单子顺序问下一条（问过的不要再问），答案用来判断对错和给提示，不要提前说出来。"
            if drilling else "用户说“考考我”时，从第一条开始问；答案到时候会给你。平时聊天不要提这些题。")
    if live:
        note = "仅在用户要求复习时按顺序出题。答案是私教的内部参考，只有用户作答后才用于判断、提示，不得提前透露。"
    return f"\n\n## 今天可以复习的（共 {len(picked)} 条）\n{note}\n" + "\n".join(lines)


def _opener_turn(attached: list[str]) -> dict:
    """“陪我聊”时 AI 先开口：在 AI 的开场白前补一条用户消息，请它开个头。"""
    return {"role": "user", "content": [{"type": "text", "text": t} for t in attached + [DISCUSS_OPENER]]}


def _chat_history(conv: Conversation, current_audio: str | None = None, voice_mode: bool = False,
                  live_audio_id: int | None = None, opener: bool = False, listen_pos: float | None = None,
                  current_images: list[str] | None = None, listen: tuple[str, int | None] | None = None,
                  live: bool = False, tutor_intent=None, tutor_context=None, history_images: bool = True) -> list[dict]:
    """组装发给模型的对话历史。历史中的语音消息只发转写文字（省费用）；
    本轮的录音以原声发送，让模型听到真实发音：语音对话里是 current_audio（还没存成消息），
    语音输入里是已存好的消息 live_audio_id。opener：这一轮是 AI 先开口（讨论模式的开场白）。"""
    db = object_session(conv)
    from .tutor.features import feature_enabled
    from .tutor.policy import TurnIntent, teaching_policy, prompt_rules
    from .tutor import coaching
    tutor_on = db is not None and feature_enabled(db, 'teaching_policy')
    policy = teaching_policy(None, tutor_intent or TurnIntent())
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if db is not None and gap_learning_enabled():
        from .gap_learning.opportunities import prompt_block
        weave_context=prompt_block(db,conv,tutor_context,blocked=bool(tutor_intent and not policy.allow_weave))
    else:
        weave_context=(weave.rules(weave.targets(db, conv)) if db is not None and (not tutor_on or tutor_intent is None or policy.allow_weave) else "")
    system = (CHAT_SYSTEM + (VOICE_MODE_RULES if voice_mode else "")
              + (memory.context_block(db) if db is not None else "")  # agent.md + 用户画像
              + _materials_context(conv, listen_pos, listen or _listen_state(None, listen_pos))
              + (gap_discuss.context_block(db, conv) if db is not None and conv.gap_id else "")  # 从 GAP 库「继续聊」
              + weave_context
              + (_drill_block(db, conv, live=live) if db is not None else ""))  # 用户说“考考我”时专门复习
    if conv.summary:
        system += f"\n\n## 今天早些时候聊过的（摘要）\n{conv.summary}"
    if tutor_on:
        if tutor_intent is None:
            from .tutor.policy import RULES
            system += RULES + '\n以上复习候选仅在用户自然闲聊、当前没有求助或播放要求时使用；未知意图先接话，不硬塞复习。'
        else:
            system += prompt_rules(policy)
    if db is not None and feature_enabled(db, 'preferences') and not coaching.enabled():
        from datetime import timezone
        from .tutor.contracts import RequestContext
        from .tutor.preferences import resolve_preferences
        from .tutor.adaptation import build_adaptation_rules
        user = next((m for m in reversed(conv.messages) if m.role == 'user'), None)
        ctx = tutor_context or RequestContext(f'message:{user.id}' if user else uuid.uuid4().hex,
                    user.text if user else '', user.id if user else None, conv.id, None, 'http', None,
                    datetime.now(timezone.utc))
        system += build_adaptation_rules(resolve_preferences(db, ctx))
    if db is not None and coaching.enabled():
        user = next((m for m in reversed(conv.messages) if m.role == 'user' and m.deleted_at is None), None)
        from .tutor.contracts import RequestContext
        from datetime import timezone
        ctx = tutor_context or (coaching.request_context(user) if user else RequestContext(
            uuid.uuid4().hex, '', None, conv.id, None, 'http', None, datetime.now(timezone.utc)))
        if current_audio and tutor_context is None:
            # Uploaded audio is a new, not-yet-saved turn, never the prior one.
            from dataclasses import replace
            ctx = replace(ctx, turn_id=uuid.uuid4().hex, user_text='', source_message_id=None)
        system += coaching.prompt_block(db, ctx)
    history: list[dict] = [{"role": "system", "content": system}]
    shown = memory.visible_messages(conv)  # 太长时较早的部分只给摘要
    with_images = [m.id for m in shown if m.role == "user" and m.images]
    recent_images = set(with_images[-MAX_HISTORY_IMAGES:])
    attached: list[str] = []  # 附上资料不单独成一条消息，提示并进下一条用户消息，免得连着两条 user
    for m in shown:
        if m.role == "material":
            attached.append(f"（我附上了学习资料《{m.text}》）")
        elif m.role == "user":
            live = m.id == live_audio_id and m.audio_path
            parts: list[dict] = [{"type": "text", "text": t} for t in attached]
            attached = []
            if m.text or not live:
                parts.append({"type": "text", "text": m.text or ("（语音）" if m.audio_path else "（请看截图）")})
            if fixes := correct.summary(m.correction):
                parts.append({"type": "text", "text": f"（系统已在这句上标出：{fixes}）"})
            if m.images and not history_images:
                parts.append({'type':'text','text':'（此前附过截图；当前实时通话不含截图原图，请参考当时的文字和回答。若新的图片细节无法从上下文确定，请用户重新附图，不要猜。）'
                              + ('\n此前提取的图片文字：'+m.image_text[:4000] if m.image_text else '')})
            elif m.images and m.id in recent_images:
                parts += [llm.image_part(config.UPLOAD_DIR / p) for p in m.images]
            elif m.images:
                parts.append({"type": "text", "text": "（这里有一张较早的截图，已不再附上，请参考你当时的回答）"})
            if live:
                parts.append(llm.audio_part(config.UPLOAD_DIR / m.audio_path))
            history.append({"role": "user", "content": parts})
        else:
            if attached:  # 附上资料后紧跟着 AI 的话：那是讨论模式的开场白
                history.append(_opener_turn(attached))
                attached = []
            history.append({"role": "assistant", "content": m.text})
    if opener:
        history.append(_opener_turn(attached))
    if current_audio:
        parts = [{"type": "text", "text": t} for t in attached]
        parts += [llm.image_part(config.UPLOAD_DIR / p) for p in current_images or []]
        history.append({"role": "user", "content": parts + [llm.audio_part(config.UPLOAD_DIR / current_audio)]})
    return history


# ---------- 语音对话 ----------

_pool = ThreadPoolExecutor(max_workers=8)
if not llm.is_mock():
    # LiteLLM 第一次导入要好几秒；启动时先导入，免得第一条消息等太久。
    # 不能放到后台线程：导入过程中会给日志装过滤器，和服务器启动日志并发时会崩溃
    import litellm  # noqa: F401


@app.post("/api/conversations/{conv_id}/voice")
def send_voice(conv_id: int, audio: UploadFile = File(...), db: Session = Depends(get_db)):
    """一轮语音对话：用户录音（16kHz WAV）→ 同时转写和生成回复 → 合成语音。"""
    from . import omni_output
    if omni_output.enabled():raise HTTPException(400,'请使用实时通话，或将录音转成文字后确认发送')
    conv = _get_conv(db, conv_id)
    audio_path = _save_wav(audio)

    # 先组装历史（不含本轮），再并行：转写本轮原话 + 听原声生成回复
    from .tutor.coaching import begin_context
    coaching_ctx = begin_context(conv.id)
    history = _chat_history(conv, current_audio=audio_path, voice_mode=True, tutor_context=coaching_ctx)
    f_text = _pool.submit(llm.complete, _transcribe_messages(audio_path), config.VOICE_MODEL)
    f_reply = _pool.submit(llm.complete, history, config.VOICE_MODEL)
    try:
        transcript = f_text.result().strip()
        reply = f_reply.result().strip()
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    if voice.is_no_speech(transcript):
        raise HTTPException(400, voice.NO_SPEECH)

    reply_audio = None
    if tts.enabled():
        try:
            reply_audio = tts.synthesize(markers.split_extra(markers.strip(reply))[0])  # 拓展段不读
        except tts.TTSError:
            reply_audio = None  # 前端退回设备自带朗读

    user_msg = Message(conversation_id=conv.id, role="user", text=transcript, audio_path=audio_path)
    ai_msg = Message(conversation_id=conv.id, role="assistant", text=reply, audio_path=reply_audio)
    db.add_all([user_msg, ai_msg])
    _set_title(conv, transcript)
    db.commit()
    _schedule_title(conv)
    from .tutor.coaching_observer import schedule
    schedule(user_msg.id, ai_msg.id, ctx=coaching_ctx)
    return {"user": message_out(user_msg), "assistant": message_out(ai_msg)}


class _in_background:
    """在后台线程里先把生成器跑起来（比如模型的流式回答），前台随后再按顺序取；close() 让后台停下。"""

    def __init__(self, gen):
        self._q: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        _pool.submit(self._run, gen)

    def _run(self, gen):
        try:
            for item in gen:
                if self._stop.is_set():
                    break
                self._q.put(("item", item))
            self._q.put(("end", None))
        except Exception as e:  # noqa: BLE001  原样交给前台抛出
            self._q.put(("error", e))

    def __iter__(self):
        while True:
            kind, value = self._q.get()
            if kind == "item":
                yield value
            elif kind == "end":
                return
            else:
                raise value

    def close(self):
        self._stop.set()


def _save_wav(audio: UploadFile) -> str:
    data = audio.file.read()
    if not data.startswith(b"RIFF") or len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(400, "录音格式不对或太长")
    audio_path = f"{uuid.uuid4().hex}.wav"
    (config.UPLOAD_DIR / audio_path).write_bytes(data)
    _require_speech(audio_path)
    return audio_path


def _require_speech(audio_path: str):
    """录音里没有说话的声音（静音、只有底噪）就不交给模型：模型听到静音会编出一句话来。"""
    if not voice.has_speech(config.UPLOAD_DIR / audio_path):
        (config.UPLOAD_DIR / audio_path).unlink(missing_ok=True)
        raise HTTPException(400, voice.NO_SPEECH)


def _transcribe_messages(audio_path: str) -> list[dict]:
    return [
        {"role": "system", "content": TRANSCRIBE_SYSTEM},
        {"role": "user", "content": [llm.audio_part(config.UPLOAD_DIR / audio_path)]},
    ]


_tts_pool = ThreadPoolExecutor(max_workers=3)  # 逐句合成，和模型调用分开，互不占用


def _spoken_reply(history: list[dict], out: queue.Queue, stop: threading.Event | None = None, deltas=None, on_sentence=None) -> bool:
    """生成回复并按句切开、逐句流式合成。往 out 里放 sentence / pcm / audio_fail / reply_done / tts_done / error。
    stop 被设置后不再生成、不再合成（比如发现用户其实没说话）。返回是否在服务器上合成语音（否则前端用设备自带的朗读）。"""
    from . import omni_output
    if omni_output.enabled() and deltas is None:
        return omni_output.spoken_reply(sys.modules[__name__],history,out,stop)
    if maintenance_rollout.enabled():
        from .speech_pipeline import _spoken_reply as ordered_reply
        return ordered_reply(history, out, stop, deltas, on_sentence)
    stop = stop or threading.Event()
    use_tts = tts.enabled()
    to_speak: queue.Queue = queue.Queue()  # 待合成的句子

    def run_reply():
        parts, buf, count, extra = [], "", 0, False

        def emit(found):
            nonlocal count, extra
            for s in found:
                for mk in markers.parse(s):  # 暗号不读出来，单独告诉前端
                    out.put(("marker", mk))
                s = markers.strip(s)
                if not extra and (m := markers.EXTRA.search(s)):  # 到了“拓展：”：前面照读，后面只显示
                    head, s, extra = s[:m.start()].strip(), s[m.start():].strip(), True
                    if head:
                        out.put(("sentence", count, head))
                        to_speak.put((count, head))
                        count += 1
                if not s:
                    continue
                if extra:
                    out.put(("extra", s))
                    continue
                out.put(("sentence", count, s))
                to_speak.put((count, s))
                count += 1

        try:
            for delta in (deltas if deltas is not None else llm.stream(history, config.VOICE_MODEL)):
                if stop.is_set():
                    break
                parts.append(delta)
                found, buf = voice.split_sentences(buf + delta)
                emit(found)
            emit(voice.split_sentences(buf, final=True)[0])
            out.put(("reply_done", "".join(parts).strip()))
        except llm.LLMError as e:
            out.put(("error", str(e)))
        finally:
            to_speak.put(None)

    def run_tts():
        pcm = bytearray()
        while (item := to_speak.get()) is not None:
            index, sentence = item
            if stop.is_set():
                continue
            sentence_pcm = bytearray()
            try:
                for chunk in tts.stream_pcm(sentence):
                    if stop.is_set():
                        break
                    pcm.extend(chunk)
                    sentence_pcm.extend(chunk)
                    out.put(("pcm", index, chunk))
                if on_sentence and sentence_pcm and not stop.is_set():
                    on_sentence(index, sentence, bytes(sentence_pcm))
            except tts.TTSError:
                out.put(("audio_fail", index, sentence))
            except Exception:
                out.put(("error", "语音保存失败，请重试"))
                stop.set()
        out.put(("tts_done", bytes(pcm)))

    _pool.submit(run_reply)
    if use_tts:
        _tts_pool.submit(run_tts)
    return use_tts


@app.post("/api/conversations/{conv_id}/voice/stream")
def send_voice_stream(conv_id: int, audio: UploadFile = File(...), pos: float | None = Form(None),
                      listen: str | None = Form(None), images: list[UploadFile] | None = File(None),
                      db: Session = Depends(get_db)):
    """一轮语音对话（流式）。三件事同时进行：转写原话、生成回复并按句切开、逐句流式合成语音。
    事件：transcript（原话）、sentence（回复的一句）、pcm（一小段语音，24kHz 单声道 16 位，base64）、
    audio_fail（这一句合成失败）、done（保存好的两条消息）；出错时为 error。"""
    from . import omni_output
    if omni_output.enabled():raise HTTPException(400,'请使用实时通话，或将录音转成文字后确认发送')
    conv = _get_conv(db, conv_id)
    image_paths = _save_images(images or [])  # 通话中挂上的截图（跟这句话一起问）
    audio_path = _save_wav(audio)
    listen_now = _listen_state(listen, pos)
    from .tutor.coaching import begin_context
    coaching_ctx = begin_context(conv.id)
    history = _chat_history(conv, current_audio=audio_path, voice_mode=True, listen_pos=pos, current_images=image_paths,
                            listen=listen_now, tutor_context=coaching_ctx)
    context = _last_ai_text(conv)
    out: queue.Queue = queue.Queue()  # 各线程产生的事件，按到达顺序发给前端
    f_text = _pool.submit(llm.complete, _transcribe_messages(audio_path), config.VOICE_MODEL)
    f_text.add_done_callback(lambda f: out.put(("transcript", f)))
    stop = threading.Event()
    use_tts = _spoken_reply(history, out, stop)

    def events():
        waiting = {"transcript", "reply"} | ({"tts"} if use_tts else set())
        transcript, reply, pcm, fix = "", "", b"", None
        held: list[str] = []  # 原话转写出来之前生成的句子和声音：确认有人说话才发出去
        while waiting:
            kind, *rest = out.get()
            if kind == "transcript":
                waiting.discard("transcript")
                try:
                    transcript = rest[0].result().strip()
                except llm.LLMError as e:
                    yield _sse({"type": "error", "detail": str(e)})
                    return
                if voice.is_no_speech(transcript):  # 模型说没人说话：这一轮的回答不要了，后台也停下
                    stop.set()
                    for p in [audio_path, *image_paths]:
                        (config.UPLOAD_DIR / p).unlink(missing_ok=True)
                    yield _sse({"type": "error", "detail": voice.NO_SPEECH})
                    return
                yield _sse({"type": "transcript", "text": transcript})
                yield from held
                held = None
                if correct.needs_check(transcript, spoken=True):  # 转写出来后纠错，和回答、合成同时进行
                    waiting.add("correction")
                    f_corr = _pool.submit(correct.check, transcript, context, True)
                    f_corr.add_done_callback(lambda f: out.put(("correction", f)))
            elif kind == "correction":
                waiting.discard("correction")
                fix = _correction_of(rest[0])
                if fix and fix["edits"]:
                    yield _sse({"type": "correction", "text": transcript, "correction": fix})
            elif kind in ("sentence", "pcm", "audio_fail", "marker", "extra"):
                if kind == "marker":
                    ev = _sse({"type": "marker", **rest[0]})
                elif kind == "extra":  # 拓展段：只显示，不读
                    ev = _sse({"type": "extra", "text": rest[0]})
                elif kind == "sentence":
                    ev = _sse({"type": "sentence", "index": rest[0], "text": rest[1]})
                elif kind == "pcm":
                    ev = _sse({"type": "pcm", "index": rest[0], "rate": tts.PCM_RATE,
                               "data": base64.b64encode(rest[1]).decode()})
                else:
                    ev = _sse({"type": "audio_fail", "index": rest[0], "text": rest[1]})
                if held is None:
                    yield ev
                else:
                    held.append(ev)
            elif kind == "reply_done":
                waiting.discard("reply")
                reply = rest[0]
            elif kind == "tts_done":
                waiting.discard("tts")
                pcm = rest[0]
            elif kind == "error":
                yield _sse({"type": "error", "detail": rest[0]})
                return

        with SessionLocal() as s:
            fixed_reply = _listen_fixup(transcript, reply, listen_now, s)
        if fixed_reply != reply:  # 补上的暗号也告诉前端（语音的暗号是边说边发的）
            new = markers.added(reply, fixed_reply)
            for mk in new:
                yield _sse({"type": "marker", **mk})
            reply = fixed_reply
        with SessionLocal() as s:
            user_msg = Message(conversation_id=conv_id, role="user", text=transcript, audio_path=audio_path, correction=fix,
                               image_path=image_paths[0] if image_paths else None, more_images=image_paths[1:] or None)
            ai_msg = Message(conversation_id=conv_id, role="assistant", text=reply,
                             audio_path=voice.write_wav(pcm, tts.PCM_RATE) if pcm else None)
            s.add_all([user_msg, ai_msg])
            conv2 = s.get(Conversation, conv_id)
            _set_title(conv2, transcript)
            s.commit()
            _schedule_title(conv2)
            from .tutor.coaching_observer import schedule
            schedule(user_msg.id, ai_msg.id, ctx=coaching_ctx)
            done = _sse({"type": "done", "user": message_out(user_msg), "assistant": message_out(ai_msg)})
        yield done

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


def _recall_turn(g: Gap) -> dict:
    enc = g.encounters[-1] if g.encounters else None
    mine = f" | 当时我说的：{enc.attempts[-1]['text'][:80]}" if enc and enc.attempts else ""
    answer = re.sub(r"\s+", " ", f"{g.unit.display}；{g.answer}").strip()[:160]
    text = RECALL_OPENER.format(
        id=g.id, category=g.category or taxonomy.guess_category(g.unit.unit_type, g.gap_type),
        label=g.label or taxonomy.guess_label(g.gap_type), question=g.recall_question or g.unit.display,
        answer=answer, mine=mine)
    return {"role": "user", "content": text}


@app.post("/api/conversations/{conv_id}/opener")
def stream_opener(conv_id: int, body: OpenerIn | None = None, db: Session = Depends(get_db)):
    """AI 先开口：“陪我聊”附上资料后先开个头；或者首页点了一条 GAP，寒暄一句就问它（gap_id）。
    打字时逐段流式（delta）；语音对话里逐句合成（sentence / pcm / audio_fail / marker）。最后是 done（保存好的消息）。"""
    conv = _get_conv(db, conv_id)
    discuss = bool(body and body.discuss and conv.gap_id)
    gap = _get_gap(db, body.gap_id) if body and body.gap_id and not discuss else None
    if gap is None and not discuss and not any(m.role == "material" for m in conv.messages):
        raise HTTPException(400, "先附上一份资料")
    spoken = gap is not None or discuss or conv.source == "voice"
    if discuss:  # 「继续聊」：GAP 已经在系统提示里，这句开场请求不存进对话
        history = _chat_history(conv, voice_mode=True) + [{"role": "user", "content": gap_discuss.OPENER}]
    elif gap is not None:  # 这句请求不存进对话，Iris 的回答（带 [复习:编号]）照常存
        history = _chat_history(conv, voice_mode=True) + [_recall_turn(gap)]
    else:
        history = _chat_history(conv, voice_mode=spoken, opener=True)

    def save(text: str, pcm: bytes = b"") -> str:
        with SessionLocal() as s:
            msg = Message(conversation_id=conv_id, role="assistant", text=text,
                          audio_path=voice.write_wav(pcm, tts.PCM_RATE) if pcm else None)
            s.add(msg)
            s.commit()
            return _sse({"type": "done", "assistant": message_out(msg)})

    def text_events():
        from . import omni_output
        if omni_output.enabled():
            parts=[];pcm=bytearray();complete=False
            try:
                for kind,value in omni_output.stream(history):
                    if kind=='text':
                        parts.append(value);yield _sse({'type':'delta','text':value})
                    elif kind=='pcm':pcm.extend(value)
                    elif kind=='complete':complete=True
            except omni_output.OutputError:
                yield _sse({'type':'error','detail':'Omni 回答未完整返回，请重试'})
            if parts:yield save(''.join(parts),bytes(pcm) if complete else b'')
            return
        parts = []
        try:
            for delta in llm.stream(history):
                parts.append(delta)
                yield _sse({"type": "delta", "text": delta})
        except llm.LLMError as e:
            yield _sse({"type": "error", "detail": str(e)})
            return
        yield save("".join(parts).strip())

    def voice_events():
        out: queue.Queue = queue.Queue()
        waiting = {"reply"} | ({"tts"} if _spoken_reply(history, out) else set())
        reply, pcm = "", b""
        while waiting:
            kind, *rest = out.get()
            if kind == "sentence":
                yield _sse({"type": "sentence", "index": rest[0], "text": rest[1]})
            elif kind == "marker":
                yield _sse({"type": "marker", **rest[0]})
            elif kind == "extra":
                yield _sse({"type": "extra", "text": rest[0]})
            elif kind == "pcm":
                yield _sse({"type": "pcm", "index": rest[0], "rate": tts.PCM_RATE,
                            "data": base64.b64encode(rest[1]).decode()})
            elif kind == "audio_fail":
                yield _sse({"type": "audio_fail", "index": rest[0], "text": rest[1]})
            elif kind == "reply_done":
                waiting.discard("reply")
                reply = rest[0]
            elif kind == "tts_done":
                waiting.discard("tts")
                pcm = rest[0]
            elif kind == "error":
                yield _sse({"type": "error", "detail": rest[0]})
                return
        yield save(reply, pcm)

    return StreamingResponse(voice_events() if spoken else text_events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


@app.post("/api/messages/{message_id}/english")
def message_english(message_id: int, db: Session = Depends(get_db)):
    """以前的消息没有英文版：显示时补一次（只补 english，已有的纠错标记不动）。"""
    msg = db.get(Message, message_id)
    if msg is None or msg.deleted_at is not None or msg.role != "user":
        raise HTTPException(404, "消息不存在")
    fresh = msg.created_at and datetime.now() - msg.created_at < timedelta(minutes=2)  # 刚发的：纠错还在路上，不重复查
    if fresh or (msg.correction or {}).get("english") or msg.kind == "incomplete" or not correct.needs_check(msg.text):
        return {"correction": msg.correction}
    conv_id, text, spoken = msg.conversation_id, msg.text, bool(msg.audio_path)
    context = next((m.text for m in reversed(msg.conversation.messages) if m.role == "assistant" and m.id < message_id), None)
    db.rollback()  # 调模型时不占着数据库
    fix = correct.check(text, context, spoken)
    msg = db.get(Message, message_id)
    if fix and fix.get("english") and msg is not None and msg.text == text and msg.conversation_id == conv_id:
        msg.correction = {**(msg.correction or {"edits": fix["edits"]}), "english": fix["english"]}
        db.commit()
    return {"correction": msg.correction if msg is not None else None}


@app.post("/api/messages/{message_id}/misheard")
def mark_misheard(message_id: int, body: MisheardIn, db: Session = Depends(get_db)):
    """在 AI 的语音回复上标记“没听懂”，下次点“记录”时作为听不出的强证据。"""
    msg = db.get(Message, message_id)
    if msg is None or msg.deleted_at is not None or msg.role != "assistant":
        raise HTTPException(404, "消息不存在")
    newly = body.value and not msg.misheard
    msg.misheard = body.value
    db.commit()
    gaps = []
    if newly and msg.record_batch_id is not None:  # 已经记录过了：直接补记一张“听不出”的卡
        gaps = extract.record_misheard(db, msg.conversation, msg)
    return {**message_out(msg), "recorded": gaps}


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: int, db: Session = Depends(get_db)):
    """删一段对话和它的截图、录音文件；已记录的 GAP 和文字上下文保留。"""
    manage.delete_conversations(db, [_get_conv(db, conv_id).id])
    return {"ok": True}


@app.post("/api/conversations/delete")
def delete_conversations(body: DeleteConversationsIn, db: Session = Depends(get_db)):
    """批量删除对话。record_first 时在后台先记录再删，进度和结果用 /api/record/status 查。"""
    if not body.ids:
        raise HTTPException(400, "没有选中对话")
    if body.record_first:
        try:
            return {"job": record_all.start(body.ids, delete_after=True)}
        except record_all.Busy:
            raise HTTPException(409, "正在整理别的对话，等它整理完再删")
    return {"deleted": manage.delete_conversations(db, body.ids)}


@app.post("/api/conversations/{conv_id}/record")
def record_conversation(conv_id: int, db: Session = Depends(get_db)):
    conv = _get_conv(db, conv_id)
    try:
        results = extract.record(db, conv)
    except extract.NothingToRecord:
        raise HTTPException(400, "上次记录之后没有新的对话")
    except llm.LLMError as e:
        db.rollback()
        raise HTTPException(502, str(e))
    return {"gaps": results}


@app.get("/api/record/pending")
def record_pending(db: Session = Depends(get_db)):
    """还有多少对话、多少条消息没记录（包括以前记录过、后来又接着聊的对话）。"""
    items = record_all.pending(db)
    return {"conversations": len(items), "messages": sum(i["pending"] for i in items), "job": record_all.status()}


@app.post("/api/record/all")
def record_everything():
    """总的“记录”：后台一次整理所有未记录的内容，进度用 /api/record/status 查。"""
    return record_all.start()


@app.get("/api/record/status")
def record_status():
    return record_all.status()


@app.post("/api/record-batches/{batch_id}/undo")
def undo_record(batch_id: int, db: Session = Depends(get_db)):
    batch = db.get(RecordBatch, batch_id)
    if batch is None:
        raise HTTPException(404, "记录不存在")
    latest = db.scalars(select(RecordBatch.id).where(RecordBatch.conversation_id == batch.conversation_id)
                        .order_by(RecordBatch.id.desc())).first()
    if latest != batch.id or batch.before is None:
        raise HTTPException(400, "只能撤销这段对话最近一次的记录")
    clip_paths = [e.clip_path for e in db.query(Encounter).filter(Encounter.record_batch_id == batch.id) if e.clip_path]
    manage.undo_batch(db, batch)
    db.commit()
    _unlink(clip_paths)
    return {"ok": True}


# ---------- 朗读 ----------

MAX_TTS_CHARS = 5000


def _tts_cache_name(text: str) -> str:
    """同样的文字、模型、音色只合成一次。"""
    return "tts-" + hashlib.sha1(f"{config.TTS_MODEL}|{config.TTS_VOICE}|{text}".encode()).hexdigest()[:20] + ".wav"


@app.post("/api/transcribe")
def dictate(audio: UploadFile = File(...)):
    """输入框里的 🎙：说的话只转成文字放进输入框（可以改了再发），不直接发给 Iris。"""
    audio_path = _save_wav(audio)
    try:
        text = llm.complete(_transcribe_messages(audio_path), config.VOICE_MODEL).strip()
    except llm.LLMError as e:
        raise HTTPException(502, f"没转出来：{e}")
    finally:
        (config.UPLOAD_DIR / audio_path).unlink(missing_ok=True)
    if voice.is_no_speech(text):
        raise HTTPException(400, voice.NO_SPEECH)
    return {"text": text}


@app.post("/api/tts")
def text_to_speech(body: TTSIn):
    from . import omni_output
    """把一段文字合成语音（整段合成完才返回）。服务端不能合成时返回空，前端用设备朗读。"""
    if body.always:  # 用户消息的英文版：优先 Google（标准美音，慢速是重新合成的），失败再用平常的 TTS
        from . import google_tts
        if google_tts.enabled():
            try:
                return {"audio_url": _image_url(google_tts.synthesize(body.text, body.rate)), "rate_applied": True}
            except google_tts.GoogleTTSError as e:
                logging.getLogger(__name__).warning("google tts failed: %s", e)
    # 没有原声的回复（不在通话时打字的回答）：点了才用 TTS 朗读（2026-11-29）
    text = body.text.strip()[:MAX_TTS_CHARS]
    if not text or not tts.enabled():
        return {"audio_url": None}
    name = _tts_cache_name(text)
    if not (config.UPLOAD_DIR / name).exists():
        try:
            tts.synthesize(text, name)
        except tts.TTSError:
            return {"audio_url": None}
    return {"audio_url": _image_url(name)}


@app.post("/api/tts/stream")
def text_to_speech_stream(body: TTSIn):
    """「朗读」：边合成边返回声音，约半秒出声；合成完存起来，同样的文字再读直接播文件。
    有原声的回复直接播原声；没有原声的（不在通话时打字的回答、旧消息）用它朗读。
    事件：cached（已经合成过，给文件地址）或若干 pcm（一小段 24kHz 单声道 16 位，base64）→ done；出错时为 error。"""
    text = body.text.strip()[:MAX_TTS_CHARS]
    if not text:
        raise HTTPException(400, "没有要朗读的文字")
    if not tts.enabled():
        raise HTTPException(400, "没有配置服务端语音合成，用设备朗读")
    name = _tts_cache_name(text)

    def events():
        if (config.UPLOAD_DIR / name).exists():
            yield _sse({"type": "cached", "audio_url": _image_url(name)})
            return
        pcm = bytearray()
        try:
            for chunk in tts.stream_long(text):
                pcm.extend(chunk)
                yield _sse({"type": "pcm", "rate": tts.PCM_RATE, "data": base64.b64encode(chunk).decode()})
            if not pcm and maintenance_rollout.enabled():
                raise tts.TTSError("语音合成失败：没有返回声音")
        except tts.TTSError as e:
            yield _sse({"type": "error", "detail": str(e)})
            return
        if pcm:
            voice.write_wav(bytes(pcm), tts.PCM_RATE, name)
        yield _sse({"type": "done", "audio_url": _image_url(name) if pcm else None})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ---------- GAP ----------

def _query_gaps(db: Session, start: date | None, end: date | None, skill: str | None, status: str | None,
                hide_ignored: bool = False, category: str | None = None):
    stmt = select(Gap)
    if hide_ignored:  # 被忽略单元下还在观察中的 GAP 不导出
        ignored = select(Unit.id).where(Unit.ignored.is_(True))
        stmt = stmt.where(~((Gap.status == "observing") & Gap.unit_id.in_(ignored)))
    if start or end:
        occ = select(Encounter.gap_id)
        if start:
            occ = occ.where(Encounter.created_at >= datetime.combine(start, datetime.min.time()))
        if end:
            occ = occ.where(Encounter.created_at < datetime.combine(end + timedelta(days=1), datetime.min.time()))
        stmt = stmt.where(Gap.id.in_(occ))
    if status:
        stmt = stmt.where(Gap.status == status)
    gaps = db.scalars(stmt.order_by(Gap.updated_at.desc())).all()
    if skill:  # skills 是 JSON 列，在 Python 里过滤更直观
        gaps = [g for g in gaps if skill in g.skills]
    if category:
        gaps = [g for g in gaps if ((g.card.category if g.card else '') or g.category
                                    or taxonomy.guess_category(g.unit.unit_type, g.gap_type)) == category]
    return gaps


@app.get("/api/gap-graph")
def get_gap_graph(db: Session = Depends(get_db)):
    return gap_graph.graph_for(db)


@app.get("/api/gap-tree")
def gap_tree_catalog():
    return gap_tree.tree()


@app.get("/api/gaps")
def list_gaps(
    start: date | None = None,
    end: date | None = None,
    skill: str | None = None,
    status: str | None = None,
    category: str | None = None,
    db: Session = Depends(get_db),
):
    return [gap_out(g) for g in _query_gaps(db, start, end, skill, status, category=category)]


@app.patch("/api/gaps/{gap_id}")
def update_gap(gap_id: int, patch: GapPatch, db: Session = Depends(get_db)):
    gap = _get_gap(db, gap_id)
    if patch.card_title is not None and not 0 < len(patch.card_title.strip()) <= 120:
        raise HTTPException(400, "卡片标题需要 1–120 个字符")
    merged = False
    if patch.category is not None or patch.label is not None:  # 改分类：旧的 gap_type 跟着换算
        category = patch.category or gap.category or taxonomy.guess_category(gap.unit.unit_type, gap.gap_type)
        label = patch.label or gap.label or taxonomy.guess_label(gap.gap_type)
        gap.category, gap.label = category, label
        gap.skills = taxonomy.skills_of(category)
        patch.gap_type = patch.gap_type or taxonomy.gap_type_of(category, label)
    if patch.gap_type is not None and patch.gap_type != gap.gap_type:
        # 同一单元已有这种类型的 GAP：两张卡合成一张
        gap, merged = manage.change_gap_type(db, gap, patch.gap_type)
    if patch.skills is not None:
        if not patch.skills:
            raise HTTPException(400, "至少选一个类别")
        gap.skills = list(dict.fromkeys(patch.skills))
    if patch.recall_question is not None:
        gap.recall_question = patch.recall_question.strip()
    if patch.answer is not None:
        gap.answer = patch.answer.strip()
    if any(value is not None for value in (patch.card_title, patch.card_content, patch.card_category)):
        from .models import GapCard
        if gap.card is None:
            gap.card = GapCard(title=gap.unit.display, title_override=gap.unit.display)
        if patch.card_title is not None:
            gap.card.title_override = patch.card_title.strip()
        if patch.card_content is not None:
            gap.card.content_override = patch.card_content.strip()
        if patch.card_category is not None and gap.card.category != patch.card_category:
            gap.card.category, gap.card.subtype = patch.card_category, ''
    if patch.status is not None and patch.status != gap.status:
        from .gap_learning.scheduling import manual_status
        manual=manual_status(db,gap,patch.status)
        if patch.status == "active" and not manual:
            schedule.reset(gap)
        if patch.status == "solved":
            db.add(ReviewAttempt(gap_id=gap.id, mode="manual", verdict="solved"))
        gap.status = patch.status
    gap.updated_at = datetime.now()
    db.commit()
    return {**gap_out(gap), "merged": merged}


@app.get("/api/gaps/{gap_id}/card")
def gap_card(gap_id: int, db: Session = Depends(get_db)):
    """专门复习时浮出的卡片：clue 是答之前能看的线索，其余答完再展开。"""
    g = _get_gap(db, gap_id)
    enc = g.encounters[-1] if g.encounters else None
    category = g.category or taxonomy.guess_category(g.unit.unit_type, g.gap_type)
    clue = g.recall_question or g.unit.display
    if (g.label or taxonomy.guess_label(g.gap_type)) == "说不出":  # 说不出：题目里不能出现答案
        clue = clue.replace(g.unit.display, "……")
    return {
        "id": g.id,
        "category": category,
        "label": g.label or taxonomy.guess_label(g.gap_type),
        "clue": clue,
        "unit": g.unit.display,
        "sense": g.unit.sense,
        "answer": g.answer,
        "scene": enc.scene if enc else "",
        "source_text": enc.source_text if enc else None,
        "my_words": enc.attempts[-1]["text"] if enc and enc.attempts else None,
        "image_url": _image_url(enc.image_path) if enc else None,
        "audio_url": _image_url((enc.clip_path or enc.audio_path)) if enc else None,
    }


@app.delete("/api/gaps/{gap_id}")
def delete_gap(gap_id: int, db: Session = Depends(get_db)):
    gap = _get_gap(db, gap_id)
    clip_paths = [e.clip_path for e in gap.encounters if e.clip_path]
    manage.delete_gap(db, gap)
    db.commit()
    _unlink(clip_paths)
    return {"ok": True}


# ---------- 首页：最近整理的 GAP 摘要 ----------

RECALL_CHARS = 24  # 雾里漂的关键词最长多少字


def _clip_words(text: str, n: int = RECALL_CHARS) -> str:
    """太长就在词与词之间截断，加省略号（不把单词从中间切开）。"""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0] if " " in text[:n] else text[:n]
    return cut.rstrip(" ,.;:，。；：") + "…"


def recall_text(g: Gap) -> str:
    """雾里漂的关键词，一眼想起这个 GAP：说错的漂改法（“go → went”），其他只漂词、短语本身。"""
    notes = [err.get("note") for e in g.encounters for a in (e.attempts or []) for err in a.get("errors") or []]
    note = next((n for n in notes if n and "→" in n), None)
    if (g.label == "说错" or g.gap_type == "说错写错") and note:
        return _clip_words(note)
    return _clip_words(g.unit.display)


@app.get("/api/home/recall")
def home_recall(days: int = 3, limit: int = 14, db: Session = Depends(get_db)):
    """沉睡时漂在雾里的：最近几天整理入库的 GAP（每条一个很短的摘要），点一下 Iris 就醒来问它。"""
    since = datetime.now() - timedelta(days=max(1, min(days, 14)))
    recent = select(Encounter.gap_id).where(Encounter.created_at >= since)
    gaps = db.scalars(select(Gap).join(Unit).where(Gap.id.in_(recent), Gap.status.in_(("active", "observing")),
                                                   Unit.ignored.is_(False)).order_by(Gap.updated_at.desc())
                      .limit(max(1, min(limit, 30)))).all()
    return [{"gap_id": g.id, "text": recall_text(g), "category": g.category} for g in gaps]


# ---------- 语言单元 ----------

def _get_unit(db: Session, unit_id: int) -> Unit:
    unit = db.get(Unit, unit_id)
    if unit is None:
        raise HTTPException(404, "单元不存在")
    return unit


@app.patch("/api/units/{unit_id}")
def update_unit(unit_id: int, patch: UnitPatch, db: Session = Depends(get_db)):
    unit = _get_unit(db, unit_id)
    if patch.display is not None or patch.sense is not None:
        try:
            manage.rename_unit(db, unit, patch.display, patch.sense)
        except manage.UnitClash as e:
            raise HTTPException(409, f"已经有单元「{e.unit.display}」，请用“合并到…”把两者合起来")
    if patch.note is not None:
        unit.note = patch.note.strip()
    if patch.ignored is not None:
        unit.ignored = patch.ignored
    if patch.not_duplicate:
        unit.possible_dup_of = None
    unit.updated_at = datetime.now()
    db.commit()
    return {"ok": True}


@app.post("/api/units/{unit_id}/merge")
def merge_unit(unit_id: int, body: UnitMerge, db: Session = Depends(get_db)):
    source, target = _get_unit(db, unit_id), _get_unit(db, body.into)
    if source.id == target.id:
        raise HTTPException(400, "不能合并到自己")
    manage.merge_units(db, source, target)
    db.commit()
    return {"ok": True, "unit_id": target.id}


# ---------- 复习 ----------

@app.get("/api/review/next")
def review_next(ahead: bool = False, db: Session = Depends(get_db)):
    """今天到期的卡片（立即到期的最先）；ahead=true 时，没有到期的就提前取最早到期的一张。"""
    active = _query_gaps(db, None, None, None, "active")
    now = datetime.now()
    due = sorted((g for g in active if schedule.is_due(g, now)),
                 key=lambda g: (g.due_at is not None, g.due_at or g.created_at))
    pick = due[0] if due else None
    if pick is None and ahead and active:
        pick = min(active, key=lambda g: g.due_at or g.created_at)
    return {"gap": gap_out(pick) if pick else None, "due": len(due), "active": len(active)}


def _finish_attempt(db: Session, gap: Gap, attempt: ReviewAttempt) -> dict:
    attempt.before = schedule.snapshot(gap)
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if gap_learning_enabled():
        from .gap_learning.scheduling import apply_attempt
        apply_attempt(db,gap,attempt)
    else:
        schedule.apply(gap, attempt.verdict)
        gap.review_count += 1
    db.add(attempt)
    db.flush()
    return attempt_out(attempt)


@app.post("/api/review/{gap_id}/self")
def review_self(gap_id: int, body: SelfReviewIn, db: Session = Depends(get_db)):
    """自评：想起来了 = 通过，没想起来 = 未通过。"""
    gap = _get_gap(db, gap_id)
    verdict = "pass" if body.result == "remembered" else "fail"
    out = _finish_attempt(db, gap, ReviewAttempt(gap_id=gap.id, mode="self", verdict=verdict))
    db.commit()
    return {"attempt": out, "gap": gap_out(gap)}


@app.post("/api/review/{gap_id}/answer")
def review_answer(
    gap_id: int,
    text: str = Form(""),
    audio: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    """打字或语音作答，由 AI 判卷；作答中出现的新错误会留下观察。"""
    gap = _get_gap(db, gap_id)
    audio_path = None
    if audio is not None and audio.filename:
        data = audio.file.read()
        if not data.startswith(b"RIFF") or len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(400, "录音格式不对或太长")
        audio_path = f"{uuid.uuid4().hex}.wav"
        (config.UPLOAD_DIR / audio_path).write_bytes(data)
        _require_speech(audio_path)
    try:
        answer = review.transcribe(audio_path) if audio_path else text.strip()
        if audio_path and voice.is_no_speech(answer):
            raise HTTPException(400, voice.NO_SPEECH)
        if not answer:
            raise HTTPException(400, "请先作答")
        result = review.judge(gap, answer, audio_path)
    except llm.LLMError as e:
        raise HTTPException(502, str(e))

    attempt = ReviewAttempt(
        gap_id=gap.id,
        mode="voice" if audio_path else "text",
        answer_text=answer,
        audio_path=audio_path,
        verdict=result["verdict"],
        ai_verdict=result["verdict"],
        feedback={k: result[k] for k in ("comment", "corrected", "natural", "issues")},
    )
    out = _finish_attempt(db, gap, attempt)
    new_errors = review.record_new_errors(db, gap, result["issues"], answer, audio_path)
    attempt.feedback = {**attempt.feedback, "observation_ids": [e["encounter_id"] for e in new_errors]}
    db.commit()
    return {"attempt": out, "gap": gap_out(gap), "new_errors": new_errors}


@app.post("/api/review/attempts/{attempt_id}/dispute")
def dispute_attempt(attempt_id: int, body: DisputeIn, db: Session = Depends(get_db)):
    """用户认为 AI 判错了：按用户的判定重新计算进度，并把这条存为待审核的争议案例。"""
    attempt = db.get(ReviewAttempt, attempt_id)
    if attempt is None or attempt.mode not in ("text", "voice"):
        raise HTTPException(404, "作答记录不存在")
    gap = attempt.gap
    if gap.reviews[-1].id != attempt.id or not attempt.before:
        raise HTTPException(400, "只能纠正这张卡最近一次的判定")
    from .gap_learning.rollout import enabled as gap_learning_enabled
    if not gap_learning_enabled():
        schedule.restore(gap, attempt.before)
    attempt.verdict = body.verdict
    attempt.disputed = body.verdict != attempt.ai_verdict
    attempt.dispute_reason = (body.reason or "").strip() or None
    attempt.dispute_reviewed = False
    if gap_learning_enabled():
        from .gap_learning.scheduling import apply_attempt
        apply_attempt(db,gap,attempt)
    else:
        schedule.apply(gap, body.verdict, now=attempt.created_at if maintenance_rollout.enabled() else None)
    if body.verdict == "pass" and attempt.feedback:  # 判为通过：AI 当时指出的“新错误”不成立，撤掉观察
        review.undo_new_errors(db, attempt.feedback.get("observation_ids") or [])
        attempt.feedback = {**attempt.feedback, "observation_ids": []}
    db.commit()
    return {"attempt": attempt_out(attempt), "gap": gap_out(gap)}


@app.get("/api/review/disputes")
def list_disputes(reviewed: bool = False, db: Session = Depends(get_db)):
    """争议案例（用户点了“AI 判错了”），供开发者审核后整理进判卷范例。"""
    rows = db.scalars(
        select(ReviewAttempt)
        .where(ReviewAttempt.disputed.is_(True), ReviewAttempt.dispute_reviewed.is_(reviewed))
        .order_by(ReviewAttempt.id)
    ).all()
    return [
        {**attempt_out(r), "gap_type": r.gap.gap_type, "recall_question": r.gap.recall_question,
         "unit": r.gap.unit.display, "answer": r.gap.answer}
        for r in rows
    ]


# ---------- 学习资料 ----------

MAX_SUBTITLE_BYTES = 2 * 1024 * 1024
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024  # PDF / Word


def _get_material(db: Session, material_id: int) -> Material:
    m = db.get(Material, material_id)
    if m is None:
        raise HTTPException(404, "资料不存在")
    return m


def _material_light(m: Material, used_in: int = 0) -> dict:
    """列表用：不碰原文和逐词时间（一份可能几百 KB），轮询时也轻。"""
    return {
        "id": m.id, "title": m.title, "filename": m.filename, "source_note": m.source_note, "link": m.link, "kind": m.kind,
        "status": m.status, "progress": m.progress, "error": m.error, "created_at": m.created_at.isoformat(),
        "tokens": m.tokens, "group_key": m.group_key, "part_no": m.part_no, "part_total": m.part_total,
        "part_label": m.part_label, "used_in": used_in,
    }


def _material_brief(db: Session, m: Material) -> dict:
    gap_count = db.scalar(select(func.count(func.distinct(Encounter.gap_id))).where(Encounter.material_id == m.id)) or 0
    return {
        **_material_light(m),
        "segments": len(m.segments or []), "gap_count": gap_count,
        "listen": bool(m.listen), "duration": (m.listen or {}).get("duration"),
    }


@app.get("/api/materials")
def list_materials(db: Session = Depends(get_db)):
    used = dict(db.execute(select(Message.material_id, func.count(func.distinct(Message.conversation_id)))
                           .where(Message.material_id.is_not(None)).group_by(Message.material_id)).all())
    rows = db.scalars(select(Material).options(defer(Material.segments), defer(Material.listen), defer(Material.notes),
                                                defer(Material.word_times)).order_by(Material.id.desc())).all()
    return [_material_light(m, used.get(m.id, 0)) for m in rows]


@app.post("/api/materials/uploads")
def start_material_upload(body: UploadStartIn):
    """资料页上传第一步：报文件名和大小，拿到上传编号；之后每次 PUT 一片（8MB），最后 finish。"""
    material_files.drop_stale_uploads()
    try:
        return material_files.start_upload(body.filename, body.size)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/materials/uploads/{upload_id}")
async def put_material_slice(upload_id: str, offset: int, request: Request):
    data = await request.body()
    try:
        return {"received": await asyncio.to_thread(material_files.append_slice, upload_id, offset, data)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/materials/uploads/{upload_id}")
def cancel_material_upload(upload_id: str):
    try:
        material_files.cancel_upload(upload_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/materials/uploads/{upload_id}/finish")
def finish_material_upload(upload_id: str, db: Session = Depends(get_db)):
    try:
        info, path = material_files.finish_upload(upload_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    m = Material(title=(Path(info["filename"]).stem or "资料")[:200], filename=info["filename"], kind=info["kind"],
                 segments=[], status="processing", progress={"stage": "排队", "done": 0, "total": 0})
    db.add(m)
    db.commit()
    material_files.start(m.id, path)
    return _material_light(m)


@app.delete("/api/materials/group/{group_key}")
def delete_material_group(group_key: str, db: Session = Depends(get_db)):
    """一个文件切成的几份一起删。"""
    ids = db.scalars(select(Material.id).where(Material.group_key == group_key)).all()
    if not ids:
        raise HTTPException(404, "资料不存在")
    for i in ids:
        delete_material(i, db)
    return {"ok": True, "deleted": len(ids)}


@app.get("/api/materials/{material_id}")
def get_material(material_id: int, db: Session = Depends(get_db)):
    m = _get_material(db, material_id)
    gap_ids = db.scalars(select(Encounter.gap_id).where(Encounter.material_id == m.id).distinct()).all()
    gaps = [gap_out(g) for g in db.scalars(select(Gap).where(Gap.id.in_(gap_ids))).all()]
    used_in = select(Message.conversation_id).where(Message.material_id == m.id)
    convs = db.scalars(select(Conversation).where((Conversation.material_id == m.id) | Conversation.id.in_(used_in))
                       .order_by(Conversation.id.desc())).all()
    return {
        **_material_brief(db, m),
        "segments": [{"label": materials.segment_label(m.segments, i), "text": s["text"]} for i, s in enumerate(m.segments or [])],
        "notes": m.notes,
        "images": [_image_url(p) for p in m.images or []],
        "gaps": gaps,
        "conversations": [{"id": c.id, "title": c.title, "created_at": c.created_at.isoformat()} for c in convs],
    }


def _check_material_info(title: str) -> str:
    title = title.strip()
    if not title:
        raise HTTPException(400, "给资料起个标题，例如：XX 博主 第 12 期 · 拒绝邀约")
    return title[:200]


@app.post("/api/materials")
def create_material(
    title: str = Form(""),
    source_note: str = Form(""),
    link: str = Form(""),
    text: str = Form(""),
    file: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    """粘贴文字，或上传字幕/文本/PDF/Word 文件（推荐方式：最快、最准，不花转写费用）。"""
    has_file = file is not None and bool(file.filename)
    if has_file and not title.strip():
        title = Path(file.filename).stem  # 在对话里直接上传时，标题先用文件名，之后可以在资料页改
    title = _check_material_info(title)
    kind = "text"
    segments = None
    if has_file:
        ext = Path(file.filename).suffix.lower()
        if ext in (".pdf", ".docx", ".doc"):
            data = file.file.read(MAX_DOCUMENT_BYTES + 1)
            if len(data) > MAX_DOCUMENT_BYTES:
                raise HTTPException(400, f"PDF / Word 文件不能超过 {MAX_DOCUMENT_BYTES // 1024 // 1024}MB")
            try:
                segments, kind = materials.parse_document(data, ext)
            except materials.DocumentError as e:
                raise HTTPException(400, str(e))
            if materials.total_chars(segments) > materials.MAX_TEXT_CHARS:
                raise HTTPException(400, f"文字太长（超过 {materials.MAX_TEXT_CHARS // 10000} 万字），请分成几份资料")
        else:
            data = file.file.read(MAX_SUBTITLE_BYTES + 1)
            if len(data) > MAX_SUBTITLE_BYTES:
                raise HTTPException(400, "字幕/文本文件不能超过 2MB")
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("gb18030", errors="replace")
            kind = "subtitle"
    if segments is None:
        text = text.strip()
        if not text:
            raise HTTPException(400, "请粘贴资料文字，或选择字幕/文本/PDF/Word 文件")
        if len(text) > materials.MAX_TEXT_CHARS:
            raise HTTPException(400, f"文字太长（超过 {materials.MAX_TEXT_CHARS // 10000} 万字），请分成几份资料")
        segments = materials.parse_text(text)
    if not segments:
        raise HTTPException(400, "没有读出内容，检查一下文件格式")
    m = Material(title=title, source_note=source_note.strip(), link=link.strip(), kind=kind,
                 segments=segments, status="preparing")
    db.add(m)
    db.commit()
    materials.start_prepare(m.id)
    return _material_brief(db, m)


VIDEO_LINK = re.compile(r"https?://[^\s]+")


@app.post("/api/materials/link")
def create_link_material(body: LinkIn, db: Session = Depends(get_db)):
    """贴视频链接（B 站、YouTube 等）：服务器下载音频、识别出每句话和每个词的时间，用来精听。"""
    found = VIDEO_LINK.search(body.url.strip())
    if not found:
        raise HTTPException(400, "没认出链接：贴 B 站或 YouTube 的视频地址")
    url = found.group(0)
    m = Material(title="视频（正在下载）", link=url, kind="audio", segments=[], status="transcribing",
                 progress={"done": 0, "total": 0, "stage": "下载"})
    db.add(m)
    db.commit()
    materials.start_link(m.id)
    return _material_brief(db, m)


@app.get("/api/materials/{material_id}/listen")
def material_listen(material_id: int, db: Session = Depends(get_db)):
    """进度条用：整段音频地址和每句的起止（不带逐词时间，省流量）。"""
    m = _get_material(db, material_id)
    if not m.listen:
        raise HTTPException(409, "还在识别，稍等")
    return {"id": m.id, "title": m.title, "link": m.link, "audio_url": f"/uploads/{m.listen['audio']}",
            "duration": m.listen["duration"],
            "sentences": [{"i": s["i"], "s": s["s"], "e": s["e"], "text": s["text"]} for s in m.listen["sentences"]]}


@app.post("/api/materials/audio")
def create_audio_material(
    title: str = Form(""),
    source_note: str = Form(""),
    link: str = Form(""),
    chunks: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    """音频或录屏：浏览器先提取声音、切成 1 分钟一段的 WAV 上传，这里逐段转写后再备课。"""
    if not title.strip() and chunks and chunks[0].filename:
        title = "录音资料"
    title = _check_material_info(title)
    limit = materials.MAX_AUDIO_MINUTES * 60 // materials.AUDIO_CHUNK_SECONDS
    if not chunks or len(chunks) > limit:
        raise HTTPException(400, f"音频不能超过 {materials.MAX_AUDIO_MINUTES} 分钟")
    paths = save_audio_chunks(chunks, max_bytes=MAX_AUDIO_BYTES)
    m = Material(title=title, source_note=source_note.strip(), link=link.strip(), kind="audio",
                 segments=[], audio_chunks=paths, status="transcribing", progress={"done": 0, "total": len(paths)})
    db.add(m)
    db.commit()
    materials.start_transcribe(m.id)
    return _material_brief(db, m)


@app.post("/api/materials/images")
def create_image_material(
    title: str = Form(""),
    source_note: str = Form(""),
    link: str = Form(""),
    images: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    """图片资料（报纸、书页、讲义的照片或截图）：按顺序逐张抄下文字后再备课。"""
    title = _check_material_info(title.strip() or "图片资料")
    if not images or len(images) > materials.MAX_IMAGES:
        raise HTTPException(400, f"一份资料最多 {materials.MAX_IMAGES} 张图片")
    paths = save_images(images, limit=materials.MAX_IMAGES, prefix="mat-img-")
    m = Material(title=title, source_note=source_note.strip(), link=link.strip(), kind="image",
                 segments=[], images=paths, status="transcribing", progress={"done": 0, "total": len(paths)})
    db.add(m)
    db.commit()
    materials.start_ocr(m.id)
    return _material_brief(db, m)


@app.post("/api/materials/{material_id}/retry")
def retry_material(material_id: int, db: Session = Depends(get_db)):
    m = _get_material(db, material_id)
    if m.status != "failed":
        raise HTTPException(400, "资料没有出错，不需要重试")
    if m.kind == "audio" and not m.segments:
        materials.start_transcribe(m.id)
    elif m.kind == "image" and not m.segments:
        materials.start_ocr(m.id)
    else:
        materials.start_prepare(m.id)
    return {"ok": True}


@app.patch("/api/materials/{material_id}")
def update_material(material_id: int, body: MaterialPatch, db: Session = Depends(get_db)):
    m = _get_material(db, material_id)
    if body.title is not None:
        m.title = _check_material_info(body.title)
    if body.source_note is not None:
        m.source_note = body.source_note.strip()
    if body.link is not None:
        m.link = body.link.strip()
    db.commit()
    return _material_brief(db, m)


@app.delete("/api/materials/{material_id}")
def delete_material(material_id: int, db: Session = Depends(get_db)):
    """删除资料和它的原音频、截下的原声片段；用它记下的 GAP 和对话都保留（只留文字），不再关联这份资料。"""
    m = _get_material(db, material_id)
    linked = db.query(Encounter).filter(Encounter.material_id == m.id)
    paths = [*(m.audio_chunks or []), *(m.images or []), *(e.clip_path for e in linked if e.clip_path),
             *([m.listen["audio"]] if m.listen else [])]
    db.query(Conversation).filter(Conversation.material_id == m.id).update({Conversation.material_id: None})
    db.query(Message).filter(Message.material_id == m.id).update({Message.material_id: None})  # 对话里留着当时的标题
    linked.update({Encounter.material_id: None, Encounter.material_seg: None, Encounter.clip_path: None})
    db.delete(m)
    db.commit()
    _unlink(paths)
    return {"ok": True}


def _unlink(paths: list[str]):
    for p in paths:
        (config.UPLOAD_DIR / p).unlink(missing_ok=True)


# ---------- 导出 ----------

def _export_doc(db: Session, template: str, start, end, skill, status, limit=None,
                category: str | None = None) -> tuple[dict, dict]:
    _, spec = _resolve_spec(db, template)
    gaps = _query_gaps(db, start, end, skill, status, hide_ignored=True, category=category)
    suffix = ""
    kind = category or skill
    if start or end or kind:
        suffix = f"（{start or '最早'} 至 {end or '今天'}{'，' + kind if kind else ''}）"
    return templating.build_doc(db, gaps, spec, limit=limit, title_suffix=suffix), spec


@app.get("/api/export/preview")
def export_preview(
    template: str = "by_skill",
    start: date | None = None,
    end: date | None = None,
    skill: str | None = None,
    status: str | None = None,
    category: str | None = None,
    limit: int = 5,
    db: Session = Depends(get_db),
):
    doc, _ = _export_doc(db, template, start, end, skill, status, limit=max(1, min(limit, 50)), category=category)
    return {"html": templating.render_fragment(doc), "total": doc["total"], "shown": doc["shown"],
            "warnings": doc["warnings"], "title": doc["title"]}


@app.get("/api/export")
def export_gaps(
    template: str = "by_skill",
    format: Literal["html", "pdf", "print", "docx", "fragment", "md", "xlsx"] = "html",
    start: date | None = None,
    end: date | None = None,
    skill: str | None = None,
    status: str | None = None,
    category: str | None = None,
    db: Session = Depends(get_db),
):
    stem = f"gap_notes_{date.today().isoformat()}"
    from .tutor.features import feature_enabled
    from . import exports
    direct = feature_enabled(db, 'exports')
    if format == 'docx' and not direct:
        raise HTTPException(409, 'Word 导出尚未启用')
    if format == "xlsx" and not direct:  # 旧版按类别定列；新版跟同一模板快照
        gaps = _query_gaps(db, start, end, skill, status, hide_ignored=True, category=category)
        return Response(notes_xlsx.build(gaps),
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.xlsx"'})
    doc, spec = _export_doc(db, template, start, end, skill, status, category=category)
    if format == 'xlsx':
        return Response(templating.render_xlsx(doc, spec),
                        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="{stem}.xlsx"'})
    if direct and format in {'docx', 'pdf'}:
        try:
            content = exports.render_docx(doc) if format == 'docx' else exports.render_pdf(doc)
        except Exception:
            raise HTTPException(503, '导出暂时失败，请稍后重试或使用网页打印') from None
        mime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' if format == 'docx' else 'application/pdf'
        return Response(content, media_type=mime,
                        headers={'Content-Disposition': f'attachment; filename="{stem}.{format}"'})
    if format == "fragment":  # 复制粘贴到 OneNote / Word 用
        return HTMLResponse(templating.render_fragment(doc))
    if format == "md":
        return Response(templating.render_markdown_zip(doc), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{stem}_markdown.zip"'})
    return HTMLResponse(templating.render_html(doc, auto_print=format in {"pdf", "print"}),
                        headers={"Content-Disposition": f'inline; filename="{stem}.html"'})


# Outer account boundary wraps legacy HTTP middleware and complete streaming lifetimes.
app.add_middleware(accounts.AccountMiddleware)

from . import realtime_voice
from .api.tutor_audio import router as tutor_audio_router
app.include_router(tutor_audio_router)
import sys
realtime_voice.install(app, sys.modules[__name__])
from . import live_dictation
live_dictation.install(app)
