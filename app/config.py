import json
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

STORAGE_ROOT = Path(os.getenv("DATA_DIR") or BASE_DIR / "data")
ACCOUNTS_ENABLED = os.getenv("ACCOUNTS_ENABLED", "0") == "1" or (STORAGE_ROOT / "accounts.sqlite3").exists()


def __getattr__(name):
    if name in ("DATA_DIR", "UPLOAD_DIR", "DB_PATH"):
        from .tenant import data_dir
        root = data_dir()
        return root if name == "DATA_DIR" else root / ("uploads" if name == "UPLOAD_DIR" else "app.db")
    raise AttributeError(name)

# LiteLLM 格式的模型名，如 anthropic/claude-sonnet-5-5；mock 为演示模式
LLM_MODEL = os.getenv("LLM_MODEL") or "mock"
LLM_API_KEY = os.getenv("LLM_API_KEY") or None
LLM_API_BASE = os.getenv("LLM_API_BASE") or None
# 厂商专有参数（JSON），原样放进请求体，如通义千问关闭思考：{"enable_thinking": false}
LLM_EXTRA_BODY = json.loads(os.getenv("LLM_EXTRA_BODY") or "{}")

# 语音对话：能听懂录音的模型（需支持 input_audio），默认与 LLM_MODEL 相同
VOICE_MODEL = os.getenv("VOICE_MODEL") or LLM_MODEL
REALTIME_MODEL = os.getenv("REALTIME_MODEL") or ""
REALTIME_API_URL = os.getenv("REALTIME_API_URL") or ""
REALTIME_API_KEY = os.getenv("REALTIME_API_KEY") or LLM_API_KEY

# 把 AI 回复读出来：dashscope = 通义千问语音合成；browser = 用手机/浏览器自带的朗读（免费，音质看设备）
TTS_PROVIDER = os.getenv("TTS_PROVIDER") or "browser"
# 语音合成模型：qwen-audio-3.1-tts-flash + Bella_v3.1（2026-12-01 起）。打字回答点朗读、用户消息的英文版、练这句的示范都用它。
# Bella 是 3.1 音色表里唯一标明中文普通话和英文都支持的；中文音色（如龙安灵心）读英文别扭，英文音色读不了中文。
# 按 token 计费（实测每秒语音约 12.5 个输出 token），比按字符计费的 qwen3-tts-flash（原来的 Cherry）便宜一半多。
# 通话里 Iris 的声音是 omni 实时模型自带的 Tina，不走这里。
TTS_MODEL = os.getenv("TTS_MODEL") or "qwen-audio-3.1-tts-flash"
TTS_VOICE = os.getenv("TTS_VOICE") or "loongbella_v3.1"
TTS_API_URL = os.getenv("TTS_API_URL") or ""  # 为空时按模型自动选择接口
TTS_API_KEY = os.getenv("TTS_API_KEY") or LLM_API_KEY
# 用户消息的英文版、练这句示范：Google Chirp 3 HD。密钥是私密文件的路径；国内服务器要走代理
GOOGLE_TTS_KEY_FILE = os.getenv("GOOGLE_TTS_KEY_FILE") or ""
GOOGLE_TTS_PROXY = os.getenv("GOOGLE_TTS_PROXY") or ""
GOOGLE_TTS_VOICE = os.getenv("GOOGLE_TTS_VOICE") or "en-US-Chirp3-HD-Achernar"

# 从音频资料里截原声片段：用带词级时间戳的实时识别模型（通义 fun-asr-realtime）定位原句。
# 设成 off 则不截原声，听力卡改用合成音
ASR_MODEL = os.getenv("ASR_MODEL") or "fun-asr-realtime"
ASR_API_KEY = os.getenv("ASR_API_KEY") or LLM_API_KEY
# 贴视频链接时下载音频、切分段用的 ffmpeg（不在 PATH 里时写完整路径）
FFMPEG = os.getenv("FFMPEG") or "ffmpeg"
# 每天凌晨 4 点后自动整理前一天（演示模式和测试里不跑；设成 off 可以关掉）
NIGHTLY_ORGANIZE = os.getenv("NIGHTLY_ORGANIZE", "on") != "off" and LLM_MODEL != "mock"

# 访问密码；为空则不需要登录（仅限本机使用）。通过公网地址访问时必须设置
ACCESS_PASSWORD = os.getenv("ACCESS_PASSWORD") or None

# 对话结束后的整理模型（识别 GAP、判定复习、更新画像）。为空时用 LLM_MODEL。
# 例：DeepSeek 写 deepseek/deepseek-chat，Key 填 ORGANIZE_API_KEY
ORGANIZE_MODEL = os.getenv("ORGANIZE_MODEL") or LLM_MODEL
ORGANIZE_API_KEY = os.getenv("ORGANIZE_API_KEY") or None
ORGANIZE_API_BASE = os.getenv("ORGANIZE_API_BASE") or None
# 整理模型只读文字（看不了图片、听不了录音）：图片先抄成文字，录音只给转写。DeepSeek 自动按只读文字处理
ORGANIZE_TEXT_ONLY = (os.getenv("ORGANIZE_TEXT_ONLY") or "").lower() in ("1", "true", "yes") \
    or ORGANIZE_MODEL.startswith("deepseek")

# 一天的会话从几点开始算：深夜聊到 1 点仍算前一天
DAY_START_HOUR = int(os.getenv("DAY_START_HOUR") or 4)
