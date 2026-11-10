"""Offline verification of the diagnostic protocol and success criteria."""
import asyncio
import importlib.util
import json
from pathlib import Path
import wave

import pytest

spec = importlib.util.spec_from_file_location("realtime_probe", Path(__file__).resolve().parents[1] / "scripts/realtime_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def test_only_official_workspace_endpoint_accepts_a_key():
    assert probe.endpoint("test-123").startswith("wss://test-123.cn-beijing.maas.aliyuncs.com/")
    for url in ["wss://example.com/api-ws/v1/realtime", "wss://dashscope.aliyuncs.com/api-ws/v1/realtime",
                "wss://key@test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime",
                "wss://test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime?api_key=secret"]:
        with pytest.raises(ValueError): probe.endpoint(url=url)
    with pytest.raises(ValueError): probe.endpoint()


def test_sample_has_speech_and_identical_audio_for_both_paths(tmp_path):
    p = tmp_path / "input.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x00\x10" * 4800 + bytes(32000))
    pcm, wav = probe.read_audio(p)
    assert len(pcm) == 9600
    import io
    with wave.open(io.BytesIO(wav)) as w:
        assert w.readframes(w.getnframes()) == pcm


@pytest.mark.parametrize("mode", ["manual", "semantic_vad"])
def test_realtime_requires_config_transcription_audio_and_done(mode):
    from websockets.asyncio.server import serve
    async def run():
        received = []
        async def model(ws):
            await ws.send(json.dumps({"type":"session.created", "session":{"model":probe.MODEL}}))
            update = json.loads(await ws.recv()); received.append(update)
            await ws.send(json.dumps({"type":"session.updated", "session":update["session"]}))
            frames = 0
            async for raw in ws:
                e = json.loads(raw); received.append(e)
                if e["type"] == "input_audio_buffer.append": frames += 1
                if (mode == "manual" and e["type"] == "response.create") or (mode == "semantic_vad" and frames == 3):
                    for event in [
                        {"type":"conversation.item.input_audio_transcription.completed", "transcript":"hello"},
                        {"type":"response.audio_transcript.delta", "delta":"Hi"},
                        {"type":"response.audio.delta", "delta":"AAAAAA=="},
                        {"type":"response.done", "response":{"status":"completed"}},
                    ]: await ws.send(json.dumps(event))
                    break
        async with serve(model, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            result = await probe.realtime(bytes(6400), f"ws://127.0.0.1:{port}", "test-only", mode)
        assert result["audio_bytes"] == 4
        assert "transcript_ms" in result and "first_audio_ms" in result and "done_ms" in result
        assert received[0]["type"] == "session.update"
        assert any(e["type"] == "input_audio_buffer.commit" for e in received) == (mode == "manual")
    asyncio.run(run())


def test_handshake_alone_is_never_success_and_error_does_not_echo_credentials():
    from websockets.asyncio.server import serve
    async def run():
        async def model(ws):
            await ws.send(json.dumps({"type":"session.created", "session":{"model":probe.MODEL}}))
            await ws.recv()
            await ws.send(json.dumps({"type":"error", "error":{"code":"invalid_value", "message":"secret-key-should-not-appear"}}))
        async with serve(model, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            with pytest.raises(RuntimeError) as failure:
                await probe.realtime(bytes(6400), f"ws://127.0.0.1:{port}", "test-only")
        assert "invalid_value" in str(failure.value) and "secret-key" not in str(failure.value)
    asyncio.run(run())


def test_http_handshake_error_preserves_code_without_echoing_body():
    from websockets.exceptions import InvalidStatus
    from websockets.http11 import Response
    from websockets.datastructures import Headers
    error = InvalidStatus(Response(403, "Forbidden", Headers(),
        b'{"code":"Endpoint.AccessDenied","message":"secret-key-should-not-appear"}'))
    result = probe.error_result(error)
    assert result == {"error_type":"InvalidStatus", "http_status":403, "code":"Endpoint.AccessDenied"}
    assert "secret-key" not in json.dumps(result)
