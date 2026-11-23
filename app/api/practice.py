"""练这句：一句英文（你说的话改好后的英文、Iris 的回复、打字聊天里的句子），先听示范，再跟读，腾讯口语评测打分。

示范：Iris 的回复用她原来的声音（前端直接放消息自带的录音）；其他句子用 TTS（Cherry）合成。
只要这台服务器配了口语评测的密钥就能用，不限账号。
"""
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import config, tts
from . import soe_lab

router = APIRouter()
_WORDS = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
SENTENCE_WORDS = 30  # 超过这么多词按段落评


def available() -> bool:
    return soe_lab._creds() is not None


def _need():
    if not available():
        raise HTTPException(404, "Not Found")


class PracticeIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.get("/api/practice/flow")
def flow(text: str = ""):
    _need()
    from ..flow_marks import annotate
    return annotate(text[:600])


@router.post("/api/practice/session")
def session(body: PracticeIn):
    _need()
    text = body.text.strip()
    if len(_WORDS.findall(text)) == 0:
        raise HTTPException(400, "这句没有英文")
    mode = "sentence" if len(_WORDS.findall(text)) <= SENTENCE_WORDS else "paragraph"
    return {**soe_lab.sign(mode, text), "mode": mode}


@router.post("/api/practice/tts")
def demo(body: PracticeIn):
    """示范音：合成一次存起来，同一句再听直接放文件。"""
    _need()
    from ..main import _image_url, _tts_cache_name
    text = body.text.strip()
    if not tts.enabled():
        raise HTTPException(400, "服务器没有配置语音合成")
    name = _tts_cache_name(text)
    if not (config.UPLOAD_DIR / name).exists():
        try:
            tts.synthesize(text, name)
        except tts.TTSError as e:
            raise HTTPException(502, str(e))
    return {"audio_url": _image_url(name)}
