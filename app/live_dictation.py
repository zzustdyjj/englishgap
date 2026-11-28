"""输入框里的 🎙 边说边出字：浏览器送 16kHz PCM，转给实时识别，把识别到的字（已确定 + 还在变的）推回去。

说完浏览器发 "end"：提交剩下的声音，等最终结果。连不上或出错时浏览器退回整段转写（/api/transcribe）。"""

import asyncio
import base64
import json
import logging
from contextlib import nullcontext, suppress
from urllib.parse import urlsplit

from fastapi import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect

from . import accounts, auth, config, tenant
from .realtime_voice import provider_url

log = logging.getLogger(__name__)
MODEL = "qwen3-asr-flash-realtime"
MAX_FRAME = 32000          # 一帧最多 1 秒
MAX_SECONDS = 120          # 一次听写最多两分钟
_open = {}


async def _identity(browser: WebSocket):
    origin = urlsplit(browser.headers.get("origin", ""))
    if origin.scheme not in ("http", "https") or origin.netloc.lower() != browser.headers.get("host", "").lower():
        return None
    if config.ACCOUNTS_ENABLED:
        account = await asyncio.to_thread(accounts.current, browser.cookies.get(accounts.COOKIE))
        if not account or browser.query_params.get("account") != account["id"]:
            return None
        return account["id"]
    if auth.enabled() and not await asyncio.to_thread(auth.valid, browser.cookies.get(auth.COOKIE)):
        return None
    return "legacy"


async def _run(browser: WebSocket):
    url = provider_url(config.REALTIME_API_URL, MODEL)
    async with connect(url, additional_headers={"Authorization": "Bearer " + (config.REALTIME_API_KEY or "")},
                       open_timeout=8, close_timeout=2, ping_interval=15, max_size=1 << 20) as cloud:
        if json.loads(await asyncio.wait_for(cloud.recv(), 8)).get("type") != "session.created":
            raise RuntimeError("handshake")
        await cloud.send(json.dumps({"type": "session.update", "session": {
            "modalities": ["text"], "input_audio_format": "pcm", "sample_rate": 16000, "turn_detection": None}}))
        await browser.send_json({"type": "ready"})
        done = asyncio.Event()

        async def upstream():
            sent = 0
            while True:
                msg = await browser.receive()
                if msg["type"] == "websocket.disconnect":
                    raise WebSocketDisconnect()
                data = msg.get("bytes")
                if data:
                    if len(data) > MAX_FRAME or len(data) % 2:
                        raise RuntimeError("frame")
                    sent += len(data)
                    if sent > MAX_SECONDS * 32000:
                        raise RuntimeError("too_long")
                    await cloud.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(data).decode()}))
                elif msg.get("text") == "end":
                    if sent:
                        await cloud.send(json.dumps({"type": "input_audio_buffer.commit"}))
                    await cloud.send(json.dumps({"type": "session.finish"}))
                    await done.wait()
                    return

        async def downstream():
            final = []
            async for raw in cloud:
                e = json.loads(raw)
                kind = e.get("type")
                if kind == "conversation.item.input_audio_transcription.text":
                    await browser.send_json({"type": "partial", "text": "".join(final) + (e.get("text") or ""), "stash": e.get("stash") or ""})
                elif kind == "conversation.item.input_audio_transcription.completed":
                    final.append(e.get("transcript") or "")
                elif kind == "session.finished":
                    await browser.send_json({"type": "final", "text": "".join(final).strip()})
                    done.set()
                    return
                elif kind == "error":
                    raise RuntimeError("provider")

        tasks = [asyncio.create_task(upstream()), asyncio.create_task(downstream())]
        try:
            await asyncio.wait_for(asyncio.gather(*tasks), MAX_SECONDS + 30)
        finally:
            for t in tasks:
                t.cancel()


def install(app):
    @app.websocket("/api/dictate/live")
    async def live(browser: WebSocket):
        identity = await _identity(browser)
        if identity is None:
            await browser.close(code=1008)
            return
        if not config.REALTIME_API_URL or _open.get(identity, 0) >= 2:
            await browser.close(code=1013)
            return
        await browser.accept()
        _open[identity] = _open.get(identity, 0) + 1
        try:
            with tenant.scope(identity) if identity != "legacy" else nullcontext():
                await _run(browser)
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception as error:  # 浏览器收到 error 就退回整段转写
            log.warning("live dictation failed: %s", type(error).__name__ if type(error) is not RuntimeError else error)
            with suppress(Exception):
                await browser.send_json({"type": "error"})
        finally:
            _open[identity] -= 1
            with suppress(Exception):
                await browser.close()
