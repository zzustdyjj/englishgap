"""语音对话的流式处理：回复边生成边按句切开，每句交给流式合成，前端收到第一段声音就开始播放。"""

import re
import uuid
import wave

from . import config

# 中文句号、问号、叹号直接断句；英文的 . ! ? 后面要跟空白才算句末（避免 3.5、e.g. 这类被切开）
_SENTENCE_END = re.compile(r"[。！？]+[”’」）]*|[.!?]+[\"'”’)]*(?=\s)|\n+")
MIN_SENTENCE = 8  # 太短的句子（如 “Oh!”）并到下一句一起合成，减少请求次数


def split_sentences(buf: str, final: bool = False) -> tuple[list[str], str]:
    """从缓冲区切出完整的句子，返回 (句子列表, 剩下未完的部分)。final=True 时把剩下的也作为一句。"""
    sentences = []
    start = 0
    for m in _SENTENCE_END.finditer(buf):
        seg = buf[start : m.end()].strip()
        if len(seg) >= MIN_SENTENCE:
            sentences.append(seg)
            start = m.end()
    rest = buf[start:]
    if final:
        if rest.strip():
            sentences.append(rest.strip())
        rest = ""
    return sentences, rest


def write_wav(pcm: bytes, rate: int, name: str | None = None) -> str:
    """把逐句合成的原始音频存成一个 WAV 文件，方便以后重播。"""
    name = name or f"{uuid.uuid4().hex}.wav"
    path = config.UPLOAD_DIR / name
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with wave.open(str(temporary), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(pcm)
        # 读者只会见到旧完整文件或新完整文件，并发朗读不能读到半个 WAV。
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return name


# ---------- 有没有人说话 ----------
# 没说话时有的麦克风（带硬件降噪、静音门）送来的是纯 0，模型听到静音会“脑补”出一句话，
# 所以录音先过这一关，没有说话的声音就不交给模型。

FRAME_SECONDS = 0.03
SPEECH_LEVEL = 150  # 一帧（30ms）16 位采样的均方根：纯静音为 0，安静房间的底噪一般几十，说话通常上千
MIN_SPEECH_SECONDS = 0.2
NO_SPEECH = "没听到你说话：再说一次试试。如果一直这样，检查一下麦克风是不是被静音了"


def speech_seconds(path) -> float:
    """录音里像在说话的时长（音量超过 SPEECH_LEVEL 的帧加起来）。"""
    with wave.open(str(path)) as w:
        rate, data = w.getframerate(), w.readframes(w.getnframes())
    samples = memoryview(data).cast("h")
    step = max(1, int(rate * FRAME_SECONDS))
    loud = 0
    for i in range(0, len(samples) - step + 1, step):
        frame = samples[i:i + step]
        if sum(x * x for x in frame) / step >= SPEECH_LEVEL * SPEECH_LEVEL:
            loud += 1
    return loud * FRAME_SECONDS


def has_speech(path) -> bool:
    try:
        return speech_seconds(path) >= MIN_SPEECH_SECONDS
    except (wave.Error, EOFError, TypeError):
        return True  # 读不了就交给模型判断


def is_no_speech(transcript: str | None) -> bool:
    """转写结果表示没人说话（模型按要求输出 [无语音]，或只听出 [听不清]）。"""
    t = re.sub(r"[\s\[\]【】。.]", "", transcript or "")
    return t in ("", "无语音", "听不清")
