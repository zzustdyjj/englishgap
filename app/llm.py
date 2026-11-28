"""模型适配层：通过 LiteLLM 统一调用各家模型；LLM_MODEL=mock 时返回假数据，方便演示和测试。"""

import base64
import json
import mimetypes
import re
from functools import lru_cache
from pathlib import Path

from . import config


class LLMError(RuntimeError):
    pass


def is_mock() -> bool:
    return config.LLM_MODEL == "mock"


BROKEN_IMAGE_TEXT = "（这里有一张图片打不开，可能格式不支持或文件已损坏，没有附上。需要时请用户换成截图或 JPG 重新发。）"


@lru_cache(maxsize=256)
def _image_ok(path: str, size: int, mtime: float) -> bool:
    from PIL import Image
    try:
        with Image.open(path):  # 认得出格式就行（HEIC 等认不出的会在这里失败）
            pass
        return True
    except Exception:
        return False


def image_ok(path: Path) -> bool:
    """能被正常解码的图片才发给模型；一张坏图不能让之后整段对话都报错。"""
    try:
        st = path.stat()
    except OSError:
        return False
    return _image_ok(str(path), st.st_size, st.st_mtime)


def image_part(path: Path) -> dict:
    if not image_ok(path):
        return {"type": "text", "text": BROKEN_IMAGE_TEXT}
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}


def audio_part(path: Path) -> dict:
    data = base64.b64encode(path.read_bytes()).decode()
    return {"type": "input_audio", "input_audio": {"data": f"data:;base64,{data}", "format": "wav"}}


def _kwargs(model: str, messages: list[dict]) -> dict:
    kwargs = {"model": model, "messages": messages, "timeout": 120}
    if model == config.ORGANIZE_MODEL and model not in (config.LLM_MODEL, config.VOICE_MODEL):
        # 整理模型是另一家（如 DeepSeek）：用它自己的 Key 和地址，不带通义专有的参数
        if config.ORGANIZE_API_KEY:
            kwargs["api_key"] = config.ORGANIZE_API_KEY
        if config.ORGANIZE_API_BASE:
            kwargs["api_base"] = config.ORGANIZE_API_BASE
        kwargs["timeout"] = 300
        return kwargs
    if config.LLM_API_KEY:
        kwargs["api_key"] = config.LLM_API_KEY
    if config.LLM_API_BASE:
        kwargs["api_base"] = config.LLM_API_BASE
    if config.LLM_EXTRA_BODY:
        kwargs["extra_body"] = config.LLM_EXTRA_BODY
    return kwargs


def complete(messages: list[dict], model: str | None = None) -> str:
    """messages 使用 OpenAI 格式；返回模型回复的文本。model 为空时用 LLM_MODEL。"""
    model = model or config.LLM_MODEL
    if model == "mock":
        return _mock_complete(messages)

    import litellm

    try:
        resp = litellm.completion(**_kwargs(model, messages))
    except Exception as e:  # 各厂商异常类型不同，统一包装
        raise LLMError(f"模型调用失败：{e}") from e
    return resp.choices[0].message.content or ""


def stream(messages: list[dict], model: str | None = None):
    """流式生成：逐段产出回复文本。"""
    model = model or config.LLM_MODEL
    if model == "mock":
        reply = _mock_complete(messages)
        for i in range(0, len(reply), 8):
            yield reply[i : i + 8]
        return

    import litellm

    try:
        for chunk in litellm.completion(**_kwargs(model, messages), stream=True):
            delta = chunk.choices[0].delta.content if chunk.choices else None
            if delta:
                yield delta
    except Exception as e:
        raise LLMError(f"模型调用失败：{e}") from e


def parse_json(text: str) -> dict:
    """容忍模型在 JSON 外包裹 ```json 代码块或多余文字。"""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"模型没有返回 JSON：{text[:200]}")
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError as e:
        raise LLMError(f"模型返回的 JSON 无法解析：{e}") from e


# ---------- 演示模式 ----------

def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content if p.get("type") == "text")


def _mock_complete(messages: list[dict]) -> str:
    system = _text_of(messages[0]["content"]) if messages[0]["role"] == "system" else ""
    last_user = _text_of(messages[-1]["content"])

    if "起一个短名" in system:
        return "演示短名"

    if "起标题" in system:
        return "演示对话"

    if "欢迎他回来" in system:
        return "Welcome back! Last time we talked about split the bill. Want to pick up there?"

    if "用户画像" in system:
        return json.dumps({"profile": "（演示数据）日常话题能聊；常聊吃饭和学校；最近在学点餐、付账的表达。"}, ensure_ascii=False)

    if "压缩成摘要" in system:
        return "（演示数据）今天早些时候聊了周末去健身房，讲解了 split the bill。"

    if "挑错" in system:
        edits = []
        if "a apple" in last_user:
            edits.append({"type": "error", "original": "a apple", "replacement": "an apple"})
        if "want split" in last_user:
            edits.append({"type": "error", "original": "want split", "replacement": "want to split"})
        if "very busy recently" in last_user:
            edits.append({"type": "style", "original": "I'm very busy recently", "replacement": "I've been really busy lately"})
        return json.dumps({"edits": edits})

    if "正在为一期英语学习资料备课" in system:
        return json.dumps({
            "summary": "（演示数据）这期讲了几个地道表达。",
            "sections": [{"pos": "第 1 段", "title": "（演示）开场"}],
            "expressions": [{"text": "swamped", "meaning": "忙得不可开交", "quote": "I'm swamped this week.", "pos": "第 1 段"}],
        }, ensure_ascii=False)

    if "给英语学习笔记补充内容" in system:
        prompt = re.search(r"要补充的内容：(.*)", last_user)
        ids = re.findall(r"^(\d+)\. ", last_user, re.M)
        return json.dumps({"items": [{"id": int(i), "value": f"（演示）{prompt.group(1) if prompt else ''}"} for i in ids]},
                          ensure_ascii=False)

    if "设计一个导出模板" in system:
        return json.dumps({
            "name": "（演示）我的笔记模板",
            "spec": {"title": "我的笔记", "group_by": "none", "sort": "recent", "item_title": ["unit"], "blocks": [
                {"label": "意思", "source": "answer", "style": "line"},
                {"label": "音标", "source": "ai", "prompt": "美式音标", "style": "line"},
                {"label": "例句", "source": "source_texts", "style": "list"},
            ]},
            "notes": "（演示数据）配置真实模型后，AI 会照着你的样例设计模板。",
        }, ensure_ascii=False)

    if "修改导出模板" in system:
        current = parse_json(last_user.split("用户意见：")[0])
        current["blocks"] = current.get("blocks", [])[:-1]
        return json.dumps({"spec": current, "summary": "（演示数据）去掉了最后一块"}, ensure_ascii=False)

    if "判卷" in system:
        # 作答里含“错”或 wrong 时判为未通过，方便测试
        bad = "错" in last_user.split("用户作答")[-1] or "wrong" in last_user.lower()
        return json.dumps({
            "verdict": "fail" if bad else "pass",
            "comment": "（演示数据）" + ("还有问题。" if bad else "说得很好。"),
            "corrected": None,
            "natural": None,
            "issues": [{"point": "时态-叙述过去用过去式", "text": "go", "note": "go → went"}] if bad else [],
        }, ensure_ascii=False)

    if "提炼" in system and re.search(r"gap_id=\d+（专门复习问到了）", last_user):
        ids = re.findall(r"gap_id=(\d+)（专门复习问到了）", last_user)
        answers = re.findall(r"^用户[^：]*：(.+)$", last_user, re.M)
        return json.dumps({"items": [], "reviews": [
            {"gap_id": int(i), "kind": "drill", "result": "pass",
             "quote": answers[-1] if answers else "", "note": "（演示数据）"} for i in ids]}, ensure_ascii=False)

    if "提炼" in system:
        # 取对话里用户说的第一个英文片段作为语言单元
        user_lines = [l for l in last_user.splitlines() if l.startswith("用户")]
        words = re.findall(r"[A-Za-z][A-Za-z' ]*[A-Za-z]", " ".join(user_lines))
        phrase = words[0].strip() if words else "demo"
        return json.dumps(
            {
                "items": [
                    {
                        "unit": {"type": "chunk", "key": phrase, "display": phrase, "sense": None, "existing_unit_id": None},
                        "category": "表达",
                        "label": "不懂",
                        "evidence": {"strength": "strong", "kind": "提问"},
                        "recall_question": f"（演示数据）{phrase} 是什么意思？",
                        "answer": f"（演示数据）{phrase} 在当前语境中的含义。",
                        "encounter": {
                            "scene": "（演示数据）用户发来的问题",
                            "source_text": phrase,
                            "question": "这里是什么意思？",
                            "attempts": [],
                            "clarified": "（演示数据）配置真实模型后这里会是 AI 的提炼结果。",
                            "level": "已解释",
                            "image_ref": 1 if "[图片1]" in last_user else None,
                            "audio_ref": 1 if "[录音1]" in last_user else None,
                        },
                    }
                ]
            },
            ensure_ascii=False,
        )

    if "抄录图片里的文字" in system:
        return "City Opens New Library\n\nThe new library downtown opened on Monday. Hundreds of readers lined up before dawn."

    if "转写" in system:
        return "I want split the bill with my friend."

    return (
        "（演示模式：还没有配置模型，这是一条假回复。）\n"
        f"我收到了你的问题：{last_user or '[图片]'}\n\n"
        "**怎么得到真实讲解**\n"
        "- 在 .env 中设置 LLM_MODEL 和 LLM_API_KEY\n"
        "- 重启后再提问，例如 `split the bill` 是什么意思"
    )
