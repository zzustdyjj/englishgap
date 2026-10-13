import json
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR") or BASE_DIR / "data")
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "app.db"

# LiteLLM 格式的模型名，如 anthropic/claude-sonnet-5-5；mock 为演示模式
LLM_MODEL = os.getenv("LLM_MODEL") or "mock"
LLM_API_KEY = os.getenv("LLM_API_KEY") or None
LLM_API_BASE = os.getenv("LLM_API_BASE") or None
# 厂商专有参数（JSON），原样放进请求体，如通义千问关闭思考：{"enable_thinking": false}
LLM_EXTRA_BODY = json.loads(os.getenv("LLM_EXTRA_BODY") or "{}")

# 语音对话：能听懂录音的模型（需支持 input_audio），默认与 LLM_MODEL 相同
VOICE_MODEL = os.getenv("VOICE_MODEL") or LLM_MODEL

# 把 AI 回复读出来：dashscope = 通义千问语音合成；browser = 用手机/浏览器自带的朗读（免费，音质看设备）
TTS_PROVIDER = os.getenv("TTS_PROVIDER") or "browser"
# 语音合成模型：qwen-audio-3.1-tts-flash 按 token 计费（实测每秒语音约 12.5 个输出 token），比按字符计费的 qwen3-tts-flash 便宜
# 音色要和模型配套：3.1 用 longanhuan_v3.1 这类带 _v3.1 的；换回 qwen3-tts-flash 时音色用 Cherry
TTS_MODEL = os.getenv("TTS_MODEL") or "qwen-audio-3.1-tts-flash"
TTS_VOICE = os.getenv("TTS_VOICE") or "longanhuan_v3.1"
TTS_API_URL = os.getenv("TTS_API_URL") or ""  # 为空时按模型自动选择接口
TTS_API_KEY = os.getenv("TTS_API_KEY") or LLM_API_KEY

# 从音频资料里截原声片段：用带词级时间戳的实时识别模型（通义 fun-asr-realtime）定位原句。
# 设成 off 则不截原声，听力卡改用合成音
ASR_MODEL = os.getenv("ASR_MODEL") or "fun-asr-realtime"
ASR_API_KEY = os.getenv("ASR_API_KEY") or LLM_API_KEY

# 访问密码；为空则不需要登录（仅限本机使用）。通过公网地址访问时必须设置
ACCESS_PASSWORD = os.getenv("ACCESS_PASSWORD") or None
