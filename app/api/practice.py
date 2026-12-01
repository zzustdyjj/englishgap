"""练这句：一句英文（你说的话改好后的英文、Iris 的回复、打字聊天里的句子），听标准示范、看连读标注，跟着读。

不打分（2026-11-25 起去掉了腾讯口语评测）。
示范：Iris 的回复用她原来的声音（前端直接放消息自带的录音）；其他句子用平常的 TTS 合成
（2026-12-01 起 qwen-audio-3.1-tts-flash + Bella，原来是 Google）。慢速是按慢的语速重新合成，不是把录音拉慢。
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import tts

router = APIRouter()


def available() -> bool:
    return tts.enabled()


def _need():
    if not available():
        raise HTTPException(404, "Not Found")


class PracticeIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    rate: float = 1.0


@router.get("/api/practice/flow")
def flow(text: str = ""):
    _need()
    from ..flow_marks import annotate
    return annotate(text[:600])


@router.post("/api/practice/tts")
def demo(body: PracticeIn):
    """示范音：合成一次存起来，同一句、同一语速再听直接放文件。rate_applied：慢速已经合成在声音里，前端按 1 倍放。"""
    _need()
    from ..main import _image_url, _tts_file
    try:
        name, applied = _tts_file(body.text.strip(), body.rate)
    except tts.TTSError as e:
        raise HTTPException(502, str(e))
    return {"audio_url": _image_url(name), "rate_applied": applied}
