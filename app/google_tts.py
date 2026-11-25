"""Google Cloud Text-to-Speech（Chirp 3 HD）：读用户消息的英文版、练这句的示范。

国内服务器连不上 Google，请求走本机代理（GOOGLE_TTS_PROXY，服务器上是 englishgap-google-proxy 服务）。
密钥放在私密文件里（GOOGLE_TTS_KEY_FILE），不进 .env、不进代码。
慢速是让 Google 按慢的语速重新合成（speakingRate），不是把录音拉慢，这样慢下来连读还在。
同一句、同一语速只合成一次，存成文件，以后直接放。
"""

import base64
import hashlib
from pathlib import Path

import httpx

from . import config

API = "https://texttospeech.googleapis.com/v1/text:synthesize"


class GoogleTTSError(RuntimeError):
    pass


def _key() -> str | None:
    path = config.GOOGLE_TTS_KEY_FILE
    if not path:
        return None
    try:
        return Path(path).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def enabled() -> bool:
    return config.LLM_MODEL != "mock" and _key() is not None


def cache_name(text: str, rate: float) -> str:
    digest = hashlib.sha1(f"google|{config.GOOGLE_TTS_VOICE}|{rate:.2f}|{text}".encode()).hexdigest()[:24]
    return f"gtts-{digest}.mp3"


def synthesize(text: str, rate: float = 1.0) -> str:
    """合成一句英文，返回 UPLOAD_DIR 里的文件名（已经合成过就直接返回）。"""
    text = text.strip()[:1500]
    rate = min(2.0, max(0.25, float(rate or 1.0)))
    name = cache_name(text, rate)
    path = config.UPLOAD_DIR / name
    if path.exists():
        return name
    key = _key()
    if not key:
        raise GoogleTTSError("没有配置 Google 语音合成的密钥")
    body = {"input": {"text": text},
            "voice": {"languageCode": "en-US", "name": config.GOOGLE_TTS_VOICE},
            "audioConfig": {"audioEncoding": "MP3", **({"speakingRate": rate} if rate != 1.0 else {})}}
    try:
        resp = httpx.post(API, params={"key": key}, json=body, timeout=30, proxy=config.GOOGLE_TTS_PROXY or None)
    except httpx.HTTPError as e:
        raise GoogleTTSError(f"连不上 Google 语音合成：{type(e).__name__}") from e
    if resp.status_code != 200:
        try:
            detail = resp.json()["error"]["message"]
        except Exception:  # noqa: BLE001
            detail = resp.text
        raise GoogleTTSError(f"Google 语音合成失败：{resp.status_code} {detail[:200]}")
    audio = base64.b64decode(resp.json()["audioContent"])
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_bytes(audio)
    tmp.replace(path)
    return name
