"""腾讯云 智聆口语评测（新版）试用：把一段英文录音送去评测，打印每个词、每个音素的结果。

密钥放在仓库根目录的 .env.soe.local（已在 .gitignore），不要发进聊天：
    SOE_APPID=...
    SOE_SECRET_ID=...
    SOE_SECRET_KEY=...

用法：
    python scripts/soe_probe.py 录音.wav "I think so."            # 句子模式
    python scripts/soe_probe.py 录音.wav think --mode word          # 单词模式
    python scripts/soe_probe.py 录音.wav "" --mode free              # 自由说（不给原文）
录音要求：wav，16kHz、16bit、单声道。原始返回另存为 同名.soe.json。
"""
import argparse
import base64
import hashlib
import hmac
import json
import random
import sys
import time
import uuid
import wave
from pathlib import Path
from urllib.parse import quote

from websockets.sync.client import connect

ROOT = Path(__file__).resolve().parents[1]
MODES = {"word": 0, "sentence": 1, "paragraph": 2, "free": 3, "word_fix": 4}
TAGS = {0: "", 1: "多读", 2: "漏读", 3: "读错", 4: "词典里没有", 5: "标点"}


def creds() -> dict:
    env = {}
    for line in (ROOT / ".env.soe.local").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return {k: env[k] for k in ("SOE_APPID", "SOE_SECRET_ID", "SOE_SECRET_KEY")}


def signed_url(c: dict, params: dict) -> str:
    host = f"soe.cloud.tencent.com/soe/api/{c['SOE_APPID']}"
    raw = "&".join(f"{k}={params[k]}" for k in sorted(params))  # 签名用未编码的值
    sig = base64.b64encode(hmac.new(c["SOE_SECRET_KEY"].encode(), f"{host}?{raw}".encode(), hashlib.sha1).digest()).decode()
    query = "&".join(f"{k}={quote(str(params[k]), safe='')}" for k in sorted(params))
    return f"wss://{host}?{query}&signature={quote(sig, safe='')}"


def pcm_of(path: Path) -> bytes:
    try:
        with wave.open(str(path), "rb") as w:
            if (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (16000, 2, 1):
                return w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        pass
    # 手机录的 m4a / mp3 / 其他采样率：用 ffmpeg 转成 16kHz 单声道 PCM
    import shutil
    import subprocess
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            sys.exit(f"{path.name}: 不是 16kHz/16bit/单声道 wav，又找不到 ffmpeg 来转换")
    return subprocess.run([exe, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                          check=True, capture_output=True).stdout


def evaluate(path: Path, ref: str, mode: str, coeff: float) -> dict:
    c = creds()
    now = int(time.time())
    params = {"secretid": c["SOE_SECRET_ID"], "timestamp": now, "expired": now + 3600, "nonce": random.randint(1, 9_999_999),
              "voice_id": str(uuid.uuid4()), "server_engine_type": "16k_en", "eval_mode": MODES[mode],
              "score_coeff": coeff, "voice_format": 0, "text_mode": 0, "sentence_info_enabled": 0, "rec_mode": 0,
              "ref_text": ref}
    pcm = pcm_of(path)
    started = time.monotonic()
    with connect(signed_url(c, params), open_timeout=10, max_size=None) as ws:
        hello = json.loads(ws.recv(timeout=10))
        if hello.get("code") != 0:
            sys.exit(f"握手失败：{hello}")
        step = 1280  # 40ms
        for i in range(0, len(pcm), step):  # 按实时速度发，发太快服务端会断开
            ws.send(pcm[i:i + step])
            time.sleep(0.04)
        sent = time.monotonic()
        ws.send(json.dumps({"type": "end"}))
        while True:
            msg = json.loads(ws.recv(timeout=30))
            if msg.get("code") != 0:
                sys.exit(f"评测出错：{msg}")
            if msg.get("final") == 1:
                break
    msg["_latency_after_audio_s"] = round(time.monotonic() - sent, 2)
    msg["_total_s"] = round(time.monotonic() - started, 2)
    return msg


def show(msg: dict) -> None:
    r = msg.get("result") or {}
    if isinstance(r, str):
        r = json.loads(r)
    f = lambda v, k=1: "-" if v is None or v < 0 else f"{v * k:.0f}"
    total = r.get("SuggestedScore")
    k = 100 if total is not None and 0 <= total <= 1 else 1
    print(f"总分 {f(total, k)}  准确 {f(r.get('PronAccuracy'), k)}  流利 {f(r.get('PronFluency'), 100)}  完整 {f(r.get('PronCompletion'), 100)}"
          f"   （音频发完后 {msg['_latency_after_audio_s']}s 出结果）")
    for w in r.get("Words") or []:
        tag = TAGS.get(w.get("MatchTag"), w.get("MatchTag"))
        print(f"  {w.get('Word', ''):<14} {f(w.get('PronAccuracy')):>4}  {tag}")
        for p in w.get("PhoneInfos") or []:
            ptag = TAGS.get(p.get("MatchTag"), p.get("MatchTag"))
            stress = "" if p.get("Stress") == p.get("DetectedStress") else f"  重音应{'有' if p.get('Stress') else '无'}"
            acc = p.get("PronAccuracy") or 0
            acc = acc * 100 if 0 <= acc <= 1 else acc  # 音素纠错模式是 0～1 分制
            mark = "  ←" if acc < 60 or ptag else ""
            ref, got = p.get("ReferencePhone"), p.get("Phone") or "-"
            sound = f"/{ref}/ 听成 /{got}/" if ref else f"/{got}/"  # 句子模式只给标准音素
            print(f"      {sound:<16} {acc:5.0f}  {ptag}{stress}{mark}")


def run(wav: Path, ref: str, mode: str, coeff: float) -> None:
    out = evaluate(wav, ref, mode, coeff)
    wav.with_suffix(".soe.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    show(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", type=Path, help="录音；或一个文件夹（里面放 list.txt，每行：文件名<Tab>原文[<Tab>模式]）")
    ap.add_argument("ref", nargs="?", default="", help="原文；自由说给空字符串")
    ap.add_argument("--mode", choices=MODES, default="sentence")
    ap.add_argument("--coeff", type=float, default=3.5, help="1.0 最宽（儿童）… 4.0 最严（成人）")
    a = ap.parse_args()
    if a.wav.is_dir():
        for line in (a.wav / "list.txt").read_text(encoding="utf-8-sig").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            name, ref, *rest = line.split("\t") + [""]
            mode = rest[0].strip() if rest and rest[0].strip() else a.mode
            print(f"\n== {name}  「{ref}」 {mode}")
            run(a.wav / name.strip(), ref.strip(), mode, a.coeff)
    else:
        run(a.wav, a.ref, a.mode, a.coeff)
