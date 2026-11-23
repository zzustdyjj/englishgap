"""发音评测试验台（腾讯云 智聆口语评测新版）：只给 first001 用，不进对话流程。

密钥只在服务器：/soe-lab 页面向这里要一个两分钟内有效的签名地址，浏览器拿它直接连腾讯，边说边传。
"""
import base64
import hashlib
import hmac
import os
import random
import time
import uuid
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config

router = APIRouter()
PAGE = config.BASE_DIR / "app" / "soe_lab.html"
MODES = {"word": 0, "sentence": 1, "paragraph": 2, "free": 3, "word_fix": 4, "scenario": 5, "multi": 6, "word_live": 7}
KEYS = ("SOE_APPID", "SOE_SECRET_ID", "SOE_SECRET_KEY")


def _allowed() -> bool:
    if not config.ACCOUNTS_ENABLED:
        return True  # 本机开发
    from ..release_scope import account_username
    return account_username() == "first001"


def _creds() -> dict | None:
    env = {k: os.getenv(k, "") for k in KEYS}
    local = config.BASE_DIR / ".env.soe.local"  # 本机试用时的密钥文件
    if not all(env.values()) and local.exists():
        for line in local.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() in KEYS and v.strip():
                env[k.strip()] = v.strip()
    return env if all(env.values()) else None


def available() -> bool:
    """设置里显示入口：是 first001，且这台服务器配了密钥。"""
    return _allowed() and _creds() is not None


def _guard():
    if not _allowed():
        raise HTTPException(404, "Not Found")


@router.get("/soe-lab")
def page():
    _guard()
    return FileResponse(PAGE, headers={"Cache-Control": "no-cache"})


@router.get("/api/soe/flow")
def flow(text: str = ""):
    """语流标注：连读、弱读、闪音、失爆、同化、省音、s 后不送气。"""
    _guard()
    from ..flow_marks import annotate
    return annotate(text[:600])


class SessionIn(BaseModel):
    mode: str = "sentence"
    ref: str = Field(default="", max_length=2000)
    coeff: float = Field(default=3.5, ge=1.0, le=4.0)
    intermediate: bool = True


@router.post("/api/soe/session")
def session(body: SessionIn):
    _guard()
    return sign(body.mode, body.ref, body.coeff, body.intermediate)


def sign(mode: str, ref: str, coeff: float = 3.5, intermediate: bool = True) -> dict:
    """签一个两分钟内有效的评测地址，浏览器拿它直接连腾讯。"""
    c = _creds()
    if c is None:
        raise HTTPException(503, "服务器上还没有配置腾讯云口语评测的密钥")
    if mode not in MODES:
        raise HTTPException(400, "未知模式")
    now = int(time.time())
    voice_id = str(uuid.uuid4())
    params = {"secretid": c["SOE_SECRET_ID"], "timestamp": now, "expired": now + 120, "nonce": random.randint(1, 9_999_999),
              "voice_id": voice_id, "server_engine_type": "16k_en", "eval_mode": MODES[mode],
              "score_coeff": coeff, "voice_format": 0, "text_mode": 0,
              "sentence_info_enabled": int(intermediate), "rec_mode": 0, "ref_text": ref.strip()}
    host = f"soe.cloud.tencent.com/soe/api/{c['SOE_APPID']}"
    raw = "&".join(f"{k}={params[k]}" for k in sorted(params))  # 签名用未编码的值
    sig = base64.b64encode(hmac.new(c["SOE_SECRET_KEY"].encode(), f"{host}?{raw}".encode(), hashlib.sha1).digest()).decode()
    query = "&".join(f"{k}={quote(str(params[k]), safe='')}" for k in sorted(params))
    return {"url": f"wss://{host}?{query}&signature={quote(sig, safe='')}", "voice_id": voice_id}
