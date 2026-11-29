"""Iris 每次回答拿到的上下文（重做后的对话，2026-11-28）。

只有三样东西：
1. 系统指令：说话方式的固定规则 + 人设与教学原则 + 用户自己写的「关于我」。
   不带「Iris 观察到的」画像、GAP 复习、资料、其他对话的内容。
2. 这个对话的全部原话，作为一条条消息（不再拼成 JSON 塞进指令）。上下文不做任何控制：
   不压缩、不做摘要、不截断。
3. 当前这一句（打字时）和它附的截图。

打字和通话用同一份记录、同一套规则。通话开头把记录作为消息放进会话，再插一句
「（以下是这次通话）」，模型才分得清这次通话和之前的内容。
"""

from dataclasses import dataclass, field

from . import config, correct, markers, memory
from .llm import image_ok

SPOKEN_RULES = """# 怎么说话（固定规则）
- 你说的每一句都会直接念给用户听，屏幕上显示的就是你说出口的话。不用 Markdown、列表符号、表情符号或括号注释；不输出 JSON 或任何 [..] 形式的标记。
- 默认短答：先用一两句话把意思说清楚，再给一个英文例句。用户想深入时会追问，再展开。
- 用户要你慢一点、重说一遍时，直接调整语速重新说。
- 用户的话开头标着「（通话中）」的，是语音通话里说的（紧接着你的回答也是在通话里说的）；其余是打字的。你自己回答时不要写这个标记。
- 记录里看不到的细节（比如以前截图里的具体数字、价格）不要猜、不要编：直说你现在看不到，请用户再发一次截图。
- 用户 @ 过的资料，全文在记录或指令里（每段前面标着页码或时间）。问到资料时以原文为准，可以说出在第几页、几分几秒；资料里没有的就直说资料里没写，不要编。"""

CALL_MARKER = "（以下是这次通话）"
CALL_RULES = f"""
# 这是一通语音通话
- 消息记录里「{CALL_MARKER}」之前的，是这次通话开始前的内容（文字聊天或之前的通话）；之后的才是这次通话。
- 用户在通话中也可能打字发来消息，照常回答。"""

MAX_IMAGES = 3
CALL_MATERIAL_TOKENS = 60_000  # 通话里最多带这么多资料（实测再多实时模型会拒绝，第一句也太慢）
CALL_MATERIAL_BYTES = 200_000  # 指令每轮都会重发，一条消息不能超过 256KB


def material_block(mat) -> str:
    from . import materials
    head = f"【资料「{mat.title}」{('· ' + mat.part_label) if mat.part_label else ''}】"
    return f"{head}\n{materials.full_text(mat)}\n【资料「{mat.title}」结束】"


def _material_note(db, m, seen: set | None) -> str:
    """一条消息 @ 的资料。seen 不为空时（打字）：第一次 @ 放全文，之后只提名字；seen 为 None（通话）：只提名字，全文在指令里。"""
    from .models import Material
    out = []
    for mid in m.material_refs or []:
        mat = db.get(Material, mid)
        if mat is None:
            out.append("（这里 @ 过一份资料，已被删除）")
        elif seen is not None and mid not in seen:
            seen.add(mid)
            out.append(material_block(mat))
        else:
            out.append(f"（这里 @ 了资料「{mat.title}」，全文见{'前面' if seen is not None else '系统指令'}）")
    return "\n\n".join(out)


@dataclass
class Context:
    instructions: str
    items: list = field(default_factory=list)  # [{"role": "user"|"assistant", "text": str}]，按时间顺序
    latest: str = ""  # 当前这一句（打字时）；通话开头为空
    images: list = field(default_factory=list)  # 当前这一句附的截图（文件路径）


def system_prompt(db, call: bool = False) -> str:
    agent = memory.get(db, "agent").strip() or memory.DEFAULT_AGENT
    about = memory.get(db, "profile_user").strip()
    text = f"{SPOKEN_RULES}\n\n# 你的人设和教学原则（以这里为准）\n{agent}"
    if about:
        text += f"\n\n# 关于用户（用户自己写的）\n{about}"
    return text + (CALL_RULES if call else "")


def _user_text(m, attach_images: bool, materials: str = "") -> str:
    parts = [m.text or ("（语音）" if m.audio_path else "（请看截图）" if m.images else "（请看资料）" if materials else "")]
    if materials:
        parts.append(materials)
    if fixes := correct.summary(m.correction):
        parts.append(f"（系统已在这句上标出：{fixes}）")
    if m.images and not attach_images:
        note = "（这里附过截图，原图已不再附上"
        note += f"。当时记下的截图内容：{m.image_text[:2000]}）" if m.image_text else "，请参考当时的问答）"
        parts.append(note)
    return "\n".join(p for p in parts if p)


def _records(conv) -> list:
    """这个对话的全部原话（不压缩、不做摘要、不截断；以前压缩过的对话也全部带上原话）。"""
    from .voice_intent_rollout import learning_allowed
    return [m for m in conv.messages if m.role in ("user", "assistant") and (m.text or m.images) and learning_allowed(m)]


def _with_summary(conv, instructions: str) -> str:
    return instructions  # 上下文不做任何控制：没有摘要


def for_message(db, conv) -> Context:
    """打字（不在通话中）：记录里最后一条用户消息就是当前这一句。"""
    rows = _records(conv)
    last = next((i for i in range(len(rows) - 1, -1, -1) if rows[i].role == "user"), None)
    current = rows[last] if last is not None else None
    earlier = rows[:last] if last is not None else rows
    ctx = Context(_with_summary(conv, system_prompt(db)))
    seen: set = set()
    ctx.items = [_item(m, db, seen) for m in earlier]
    if current is not None:
        ctx.latest = _user_text(current, attach_images=True, materials=_material_note(db, current, seen))
        ctx.images = [config.UPLOAD_DIR / p for p in current.images[:MAX_IMAGES]]
        bad = [p for p in ctx.images if not image_ok(p)]
        if bad:
            ctx.images = [p for p in ctx.images if p not in bad]
            ctx.latest += "\n（有一张图片打不开，没有附上；需要时请用户换成截图或 JPG 重新发）"
    return ctx


def for_call(db, conv) -> Context:
    """通话开头：整段记录作为消息放进会话，后面接「以下是这次通话」。"""
    rows = _records(conv)
    ctx = Context(_with_summary(conv, system_prompt(db, call=True) + call_materials(db, conv)[0]))
    ctx.items = [_item(m, db) for m in rows]
    return ctx


def call_materials(db, conv) -> tuple[str, list[str], list[str]]:
    """通话指令里带的资料：从最近 @ 的往前取，总量不超过上限（至少带最近那一份）。
    返回（放进指令的文字，带上的资料名，没带上的资料名）。"""
    from .models import Material
    order: list[int] = []
    for m in reversed(_records(conv)):
        for mid in reversed(m.material_refs or []):
            if mid not in order:
                order.append(mid)
    blocks, used, skipped, tokens, size = [], [], [], 0, 0
    from .material_files import est_tokens
    for mid in order:
        mat = db.get(Material, mid)
        if mat is None:
            continue
        block = material_block(mat)
        t, b = est_tokens(block), len(block.encode())
        if blocks and (tokens + t > CALL_MATERIAL_TOKENS or size + b > CALL_MATERIAL_BYTES):
            skipped.append(mat.title)
            continue
        if not blocks and b > CALL_MATERIAL_BYTES:
            block = block.encode()[:CALL_MATERIAL_BYTES].decode(errors="ignore") + "\n（资料太长，后面没有放进这通电话）"
        blocks.append(block); used.append(mat.title); tokens += t; size += b
    if not blocks:
        return "", [], []
    text = "\n\n# 用户 @ 过的资料（全文，每段前标着页码或时间）\n" + "\n\n".join(reversed(blocks))
    if skipped:
        text += f"\n（还有 {len(skipped)} 份更早 @ 的资料太长，没有放进这通电话：{'、'.join(skipped)}。用户问到时请他挂断后打字问，或重新 @。）"
    return text, used, skipped


CALL_TAG = "（通话中）"


def _item(m, db=None, seen: set | None = None) -> dict:
    # 有录音/原声的消息是语音通话里说的：标出来，打字时 Iris 才知道“刚才电话里”指哪些
    # 只标在用户的话上：标在 Iris 的回答上，模型会照着在新回答开头也写一个
    if m.role == "user":
        note = _material_note(db, m, seen) if (db is not None and m.material_refs) else ""
        return {"id": m.id, "role": "user", "text": (CALL_TAG if m.audio_path else "") + _user_text(m, attach_images=False, materials=note)}
    return {"id": m.id, "role": "assistant", "text": clean_reply(markers.strip(m.text)) or "（好的）"}


def clean_reply(text: str) -> str:
    """模型偶尔照着记录在回答开头写上「（通话中）」：存之前去掉。"""
    text = (text or "").lstrip()
    for tag in (CALL_TAG, "(通话中)"):
        while text.startswith(tag):
            text = text[len(tag):].lstrip()
    return text


def items_after(conv, after_id: int, skip: set) -> list:
    """通话进行中：记录里新增的、不是这通电话自己产生的消息（比如通话中打字的一问一答），按顺序追加进会话。"""
    from sqlalchemy.orm import object_session
    db = object_session(conv)
    return [_item(m, db) for m in _records(conv) if m.id > after_id and m.id not in skip]


IMAGE_NOTE_SYSTEM = """你帮英语老师记下学生发来的截图，供之后的对话参考（之后原图不会再附上，只剩你记下的这段）。
每张图写三行，有几张图写几组（图1、图2……）。示例：
图1：手机聊天截图，朋友约周末吃饭
图里的文字：Let's grab dinner this weekend? 周六 18:30 ¥128
标记：无

第一行一句话说明这是什么（应用、网页、书页、聊天记录、试卷等）和主要内容；
第二行把图里重要的文字原样抄下来：英文一字不改；中文、数字、价格、时间、名称这类关键信息也照抄。很多时优先抄标题、被圈出或高亮的部分、完整句子和数字，最多 600 字符；
第三行写圈出、划线、高亮的字，没有写“无”。只写看到的，不猜测，不讲解，不翻译。"""


def describe_images(message_id: int):
    """用户一发图，后台就给图记一段描述（内容 + 图里的英文），存进这条消息。
    以后不管打字还是通话，Iris 都能从这段描述知道那张图大概是什么（原图只在当前这句附上）。"""
    import logging
    from .db import SessionLocal
    from .llm import complete, image_part
    from .models import Message
    with SessionLocal() as db:
        m = db.get(Message, message_id)
        if m is None or not m.images or m.image_text:
            return
        paths = [config.UPLOAD_DIR / p for p in m.images if image_ok(config.UPLOAD_DIR / p)]
    if not paths:
        return
    try:
        note = complete([{"role": "system", "content": IMAGE_NOTE_SYSTEM},
                         {"role": "user", "content": [image_part(p) for p in paths]}]).strip()
    except Exception as e:
        logging.getLogger(__name__).warning("image note failed message=%s type=%s", message_id, type(e).__name__)
        return
    with SessionLocal() as db:
        m = db.get(Message, message_id)
        if m is not None and not m.image_text and note:
            m.image_text = note[:4000]
            db.commit()


def as_messages(ctx: Context) -> list[dict]:
    """同一份上下文换成普通文字模型的格式：实时模型出错时用它兜底。"""
    from .llm import image_part
    out = [{"role": "system", "content": ctx.instructions}]
    out += [{"role": i["role"], "content": i["text"]} for i in ctx.items]
    parts = [{"type": "text", "text": ctx.latest or "请开始本轮对话。"}] + [image_part(p) for p in ctx.images]
    out.append({"role": "user", "content": parts})
    return out
