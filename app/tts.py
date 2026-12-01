"""把 AI 的回复合成为语音。TTS_PROVIDER=browser 时不在服务端合成，由前端用设备自带的朗读。

支持两种百炼接口，按模型名自动选择：
- qwen-audio-*（默认 qwen-audio-3.1-tts-flash + Bella_v3.1）：SpeechSynthesizer 接口，按 token 计费，便宜，能按语速重新合成；
- qwen3-tts-* / qwen-tts-*：多模态生成接口，按字符计费。
都用流式：边合成边返回原始音频（PCM，24kHz、单声道、16 位），第一段约半秒就到。
"""

import base64
import json
import re

import httpx

from . import config, voice

PCM_RATE = 24000  # 流式合成返回的原始音频：24kHz、单声道、16 位
CHUNK_CHARS = 300  # 长文字按句切成几段依次合成，每段不超过约 300 字

_QWEN3_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
_SPEECH_URL = "https://dashscope.aliyuncs.com/api/v1/services/audio/tts/SpeechSynthesizer"


class TTSError(RuntimeError):
    pass


def enabled() -> bool:
    return config.TTS_PROVIDER == "dashscope" and config.LLM_MODEL != "mock"


def speakable(text: str) -> str:
    """去掉 Markdown 符号，免得被读出来：*斜体*、**加粗**、`代码`、~~删除线~~、标题、引用、列表符号、链接。"""
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)  # [文字](链接) → 文字
    t = re.sub(r"^[ \t]*(#{1,6}|>+|[-+•*])[ \t]+", "", t, flags=re.M)
    t = re.sub(r"(?<!\w)(_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", t)  # _斜体_，不动 snake_case
    t = re.sub(r"[*`]+|~~", "", t)  # 星号在这里从来不需要读出来
    return re.sub(r"[ \t]{2,}", " ", t).strip()


def rate_supported() -> bool:
    """能按指定语速重新合成（慢速不是把录音拉慢）：qwen-audio-* 的 SpeechSynthesizer 接口认 rate（0.5–2，实测）。"""
    return not config.TTS_MODEL.startswith(("qwen3-tts", "qwen-tts"))


def _request(text: str, rate: float = 1.0) -> tuple[str, dict]:
    """按模型选接口和请求体。"""
    model = config.TTS_MODEL
    if not rate_supported():
        body = {"model": model, "input": {"text": text, "voice": config.TTS_VOICE, "language_type": "Auto"}}
        return config.TTS_API_URL or _QWEN3_URL, body
    body = {"model": model, "input": {"text": text, "voice": config.TTS_VOICE, "format": "pcm", "sample_rate": PCM_RATE}}
    if rate != 1:
        body["input"]["rate"] = min(2.0, max(0.5, rate))
    return config.TTS_API_URL or _SPEECH_URL, body


def split_text(text: str) -> list[str]:
    """长文字按句切成不超过约 300 字的几段；一句本身太长时硬切。"""
    sentences, _ = voice.split_sentences(speakable(text), final=True)
    pieces: list[str] = []
    for s in sentences:
        while len(s) > CHUNK_CHARS:
            pieces.append(s[:CHUNK_CHARS])
            s = s[CHUNK_CHARS:]
        if pieces and len(pieces[-1]) + len(s) + 1 <= CHUNK_CHARS:
            pieces[-1] += " " + s
        elif s:
            pieces.append(s)
    return pieces


def stream_pcm(text: str, rate: float = 1.0):
    """流式合成一段文字：边合成边产出原始音频（PCM）片段。"""
    text = speakable(text)
    if not text:
        return
    url, body = _request(text, rate)
    first, carry = True, b""
    try:
        with httpx.stream(
            "POST", url, json=body, timeout=60,
            headers={"Authorization": f"Bearer {config.TTS_API_KEY}", "X-DashScope-SSE": "enable"},
        ) as resp:
            if resp.status_code != 200:
                raise TTSError(f"语音合成失败：HTTP {resp.status_code} {resp.read().decode(errors='replace')[:200]}")
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                event = json.loads(line[5:])
                if event.get("code"):
                    raise TTSError(f"语音合成失败：{event.get('message') or event['code']}")
                data = ((event.get("output") or {}).get("audio") or {}).get("data")
                if not data:
                    continue
                chunk = base64.b64decode(data)
                if first and chunk[:4] == b"RIFF":  # qwen3-tts 的第一段带 WAV 文件头，去掉
                    pos = chunk.find(b"data")
                    chunk = chunk[pos + 8:] if pos >= 0 else chunk[44:]
                first = False
                chunk = carry + chunk
                carry = chunk[len(chunk) // 2 * 2:]  # 保证按 2 字节对齐
                if len(chunk) >= 2:
                    yield chunk[: len(chunk) // 2 * 2]
    except (httpx.HTTPError, ValueError) as e:
        raise TTSError(f"语音合成失败：{e}") from e


def stream_long(text: str, rate: float = 1.0):
    """长文字分段依次流式合成，接起来就是整段的声音。"""
    for piece in split_text(text):
        yield from stream_pcm(piece, rate)


def synthesize(text: str, name: str | None = None, rate: float = 1.0) -> str:
    """合成整段语音并保存到 UPLOAD_DIR，返回文件名。rate：语速（rate_supported() 时才生效）。"""
    pcm = b"".join(stream_long(text, rate))
    if not pcm:
        raise TTSError("语音合成失败：没有返回声音")
    return voice.write_wav(pcm, PCM_RATE, name)
