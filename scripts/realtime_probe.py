"""Compare legacy speech and Qwen Realtime with the same WAV; never writes learning data.

Run on the application server so credentials stay there. Uses the existing .env via
app.config, without importing app.main (which would initialize learning databases).
Metrics exclude Python imports and distinguish connection time from turn latency.
"""
import argparse
import asyncio
import base64
import io
import json
import math
import os
from pathlib import Path
import queue
import re
import sys
import time
from urllib.parse import urlencode, urlsplit
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODEL = "qwen3.8-omni-flash-realtime"
RECEIVE_TIMEOUT = 15
INSTRUCTIONS = "你是英语私教。简短自然地回答用户，只说一两句。不要输出 Markdown 或内部标签。"


def endpoint(workspace="", region="cn-beijing", url="", model=MODEL):
    if url:
        parsed = urlsplit(url)
        if (parsed.scheme != "wss" or parsed.username or parsed.password
                or parsed.port is not None or parsed.query or parsed.fragment
                or parsed.path != "/api-ws/v1/realtime"
                or not re.fullmatch(r"[A-Za-z0-9-]+\.(cn-beijing|ap-southeast-1)\.maas\.aliyuncs\.com", parsed.hostname or "")):
            raise ValueError("需要百炼工作空间专属 wss 地址，不要附带密钥或查询参数")
        base = url
    else:
        if not re.fullmatch(r"[A-Za-z0-9-]+", workspace):
            raise ValueError("缺少有效的百炼工作空间 ID")
        if region not in ("cn-beijing", "ap-southeast-1"):
            raise ValueError("不支持的模型地域")
        base = f"wss://{workspace}.{region}.maas.aliyuncs.com/api-ws/v1/realtime"
    return base + "?" + urlencode({"model": model})


def read_audio(path):
    with wave.open(str(path)) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            raise ValueError("测试录音必须是 16kHz、16位、单声道 WAV")
        pcm = w.readframes(w.getnframes())
    if not 6400 <= len(pcm) <= 30 * 32000:
        raise ValueError("测试录音时长必须在 0.2 到 30 秒之间")
    # Remove saved endpoint silence; both paths receive exactly the same input.
    samples = memoryview(pcm).cast("h")
    last = 0
    for start in range(0, len(samples), 480):
        frame = samples[start:start + 480]
        if math.sqrt(sum(x*x for x in frame) / len(frame)) >= 150:
            last = start + len(frame)
    if not last:
        raise ValueError("测试录音没有可检测的语音")
    pcm = pcm[:last * 2]
    with io.BytesIO() as buf:
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
        wav = buf.getvalue()
    return pcm, wav


def summary(events, origin):
    # Negative transcript latency is meaningful: text arrived before speech ended.
    return {name + "_ms": round((stamp - origin)*1000) for name, stamp in events.items()}


def error_result(error):
    """Keep useful gateway evidence without printing headers or arbitrary body text."""
    from websockets.exceptions import InvalidStatus
    result = {"error_type":type(error).__name__}
    if hasattr(error, "probe_trace"):
        result["trace"] = error.probe_trace
    if isinstance(error, InvalidStatus):
        result["http_status"] = error.response.status_code
        try:
            body = json.loads(bytes(error.response.body))
            code = body.get("code")
            if isinstance(code, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]{0,79}", code):
                result["code"] = code
        except (ValueError, TypeError, AttributeError):
            pass
    return result


def session_config(model, mode):
    audio_family = model.startswith("qwen-audio-")
    config = {
        "modalities": ["text", "audio"], "instructions": INSTRUCTIONS,
        "voice": "longanqian_v3.1" if audio_family else "Tina",
        "input_audio_format": "pcm", "output_audio_format": "pcm",
        "turn_detection": None if mode == "manual" else {
            "type": mode, "threshold": 0.5, "silence_duration_ms": 800},
    }
    if not audio_family:
        config["input_audio_transcription"] = {"model": "qwen3-asr-flash-realtime"}
    if mode == "smart_turn_v2":
        config["turn_detection"] = {"type": mode}
    return config


async def realtime(pcm, url, key, mode="semantic_vad", model=MODEL, tail_seconds=2):
    from websockets.asyncio.client import connect
    marks, events = {}, []
    audio_bytes, completed, transcribed, speech_end = 0, False, False, None
    transcript, reply = "", ""
    start = time.monotonic()
    async with connect(url, additional_headers={"Authorization": "Bearer " + key},
                       open_timeout=10, close_timeout=2, ping_interval=15,
                       max_size=4*1024*1024, max_queue=64) as ws:
        async def receive(timeout=RECEIVE_TIMEOUT):
            event = json.loads(await asyncio.wait_for(ws.recv(), timeout))
            events.append({"type": event.get("type"), "ms": round((time.monotonic()-start)*1000)})
            if event.get("type") == "error":
                # Provider messages can echo request fields: retain only the safe code.
                code = str(event.get("error", {}).get("code", "provider_error"))
                raise RuntimeError("Realtime error code=" + re.sub(r"[^\w.-]", "", code)[:80])
            return event

        async def until(kind):
            for _ in range(50):
                e = await receive()
                if e.get("type") == kind:
                    return e
            raise RuntimeError("Missing " + kind)

        created = await until("session.created")
        if created.get("session", {}).get("model") != model:
            raise RuntimeError("服务端返回的模型与指定模型不一致")
        await ws.send(json.dumps({"type": "session.update", "session": session_config(model, mode)}))
        updated = await until("session.updated")
        connection_ms = round((time.monotonic()-start)*1000)

        async def collect():
            nonlocal audio_bytes, completed, transcribed, transcript, reply
            counts = {}
            while not (completed and transcribed):
                # Manual input may legitimately produce no events until a 30s upload ends.
                timeout = RECEIVE_TIMEOUT + (len(pcm)/32000 + tail_seconds if speech_end is None else 0)
                e = await receive(timeout); kind = e.get("type"); now = time.monotonic()
                if kind in ("input_audio_buffer.speech_started", "conversation.item.input_audio_transcription.completed",
                            "response.created", "response.done"):
                    counts[kind] = counts.get(kind, 0) + 1
                    if counts[kind] > 1:
                        raise RuntimeError("Realtime detected multiple turns in one test utterance")
                if kind in ("response.created", "response.text.delta", "response.audio_transcript.delta",
                            "response.audio.delta", "response.done") and speech_end is None:
                    raise RuntimeError("Realtime responded before input finished; possible early turn split")
                if kind == "input_audio_buffer.speech_started": marks.setdefault("speech_started", now)
                elif kind == "input_audio_buffer.speech_stopped": marks.setdefault("speech_stopped", now)
                elif kind == "conversation.item.input_audio_transcription.completed":
                    marks.setdefault("transcript", now); transcribed = True
                    transcript = e.get("transcript", "")
                elif kind == "conversation.item.input_audio_transcription.failed":
                    raise RuntimeError("Realtime transcription failed")
                elif kind in ("response.text.delta", "response.audio_transcript.delta") and e.get("delta"):
                    marks.setdefault("first_text", now)
                    reply += e["delta"]
                elif kind == "response.audio.delta" and e.get("delta"):
                    audio_bytes += len(base64.b64decode(e["delta"], validate=True)); marks.setdefault("first_audio", now)
                elif kind == "response.done":
                    status = e.get("response", {}).get("status")
                    if status != "completed": raise RuntimeError("Realtime response did not complete")
                    marks["done"] = now; completed = True

        reader = asyncio.create_task(collect())
        try:
            input_started = time.monotonic()
            for offset in range(0, len(pcm), 3200):
                frame = pcm[offset:offset+3200]
                await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(frame).decode()}))
                await asyncio.sleep(max(0, input_started+(offset+len(frame))/32000-time.monotonic()))
            speech_end = time.monotonic()
            if mode == "manual":
                await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))
                await ws.send(json.dumps({"type": "response.create"}))
            else:
                # Feed actual silence for automatic endpoint detection, never manual-commit it.
                for _ in range(round(tail_seconds * 10)):
                    if reader.done(): break
                    await ws.send(json.dumps({"type": "input_audio_buffer.append", "audio": base64.b64encode(bytes(3200)).decode()}))
                    await asyncio.sleep(.1)
            await asyncio.wait_for(reader, 35)
            if not audio_bytes: raise RuntimeError("No model audio returned")
            return {"mode": mode, "model": model, "connection_ms": connection_ms,
                    "transcript": transcript, "reply": reply,
                    "audio_bytes": audio_bytes, "vad": updated.get("session", {}).get("turn_detection"),
                    **summary(marks, speech_end), "events": events}
        except Exception as error:
            error.probe_trace = {"model":model, "events":events, "audio_bytes":audio_bytes,
                                 "completed":completed, "transcribed":transcribed,
                                 "transcript":transcript, "reply":reply,
                                 **summary(marks, speech_end or start)}
            raise
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)


def legacy(wav):
    """Same parallel ASR / streamed reply / sequential TTS shape, using a short common prompt.

    1000ms endpoint delay is explicit, because the legacy client uploads only after silence.
    This is a server pipeline benchmark, not an end-to-end phone measurement.
    """
    from concurrent.futures import ThreadPoolExecutor
    import litellm  # Import before starting the timer, as the live service does.
    from app import llm, config, tts, voice
    from app.prompts import TRANSCRIBE_SYSTEM
    marks = {}; tts_queue = queue.Queue(); audio_bytes = 0
    audio = {"type":"input_audio", "input_audio":{"format":"wav", "data":"data:;base64,"+base64.b64encode(wav).decode()}}
    origin = time.monotonic()
    time.sleep(1)
    def transcribe():
        text = llm.complete([{"role":"system", "content":TRANSCRIBE_SYSTEM}, {"role":"user", "content":[audio]}], config.VOICE_MODEL)
        marks["transcript"] = time.monotonic()
        return text
    def synthesize():
        nonlocal audio_bytes
        while (sentence := tts_queue.get()) is not None:
            for chunk in tts.stream_pcm(sentence):
                if chunk: marks.setdefault("raw_first_audio", time.monotonic()); audio_bytes += len(chunk)
    with ThreadPoolExecutor(max_workers=2) as pool:
        asr = pool.submit(transcribe); tts_task = pool.submit(synthesize)
        try:
            buf = ""
            for delta in llm.stream([{"role":"system", "content":INSTRUCTIONS}, {"role":"user", "content":[audio]}], config.VOICE_MODEL):
                marks.setdefault("raw_first_text", time.monotonic())
                sentences, buf = voice.split_sentences(buf+delta)
                for sentence in sentences: tts_queue.put(sentence)
            for sentence in voice.split_sentences(buf, final=True)[0]: tts_queue.put(sentence)
        finally:
            tts_queue.put(None)
        asr.result(); tts_task.result()
    marks["done"] = time.monotonic()
    if not audio_bytes: raise RuntimeError("No legacy TTS audio returned")
    # Legacy server holds replies/audio until ASR confirms non-silent input.
    marks["first_audio"] = max(marks["raw_first_audio"], marks["transcript"])
    marks["first_text"] = max(marks["raw_first_text"], marks["transcript"])
    return {"mode":"legacy", "model":config.VOICE_MODEL, "endpoint_ms":1000,
            "audio_bytes":audio_bytes, **summary(marks, origin)}


def main():
    from app import config  # Load the existing .env before resolving optional diagnostic settings.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--workspace", default=os.getenv("DASHSCOPE_WORKSPACE_ID", ""))
    parser.add_argument("--region", default="cn-beijing")
    parser.add_argument("--endpoint", default=os.getenv("REALTIME_API_URL", ""))
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--tail-seconds", type=int, choices=range(2,11), default=2)
    parser.add_argument("--mode", choices=["legacy", "manual", "semantic_vad", "semantic_vad_ec", "smart_turn_v2", "server_vad", "both"], default="both")
    parser.add_argument("--trials", type=int, choices=range(1,6), default=2)
    args = parser.parse_args()
    pcm, wav = read_audio(args.audio)
    import logging
    logging.disable(logging.CRITICAL)
    modes = ["legacy", "semantic_vad"] if args.mode == "both" else [args.mode]
    url = endpoint(args.workspace, args.region, args.endpoint, args.model) if any(m != "legacy" for m in modes) else ""
    key = os.getenv("REALTIME_API_KEY") or config.LLM_API_KEY
    if not key: raise ValueError("服务器缺少已有的模型 API Key")
    for trial in range(args.trials):
        for mode in modes:
            try:
                result = legacy(wav) if mode == "legacy" else asyncio.run(realtime(pcm, url, key, mode, model=args.model, tail_seconds=args.tail_seconds))
                result.update({"ok":True, "trial":trial+1, "input_seconds":len(pcm)/32000})
            except Exception as error:
                result = {"ok":False, "trial":trial+1, "mode":mode, **error_result(error)}
                if type(error) is RuntimeError: result["detail"] = str(error)
            print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
