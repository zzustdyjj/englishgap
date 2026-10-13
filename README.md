# Personal English Agent（Demo）

围绕真实 GAP 的个人英语学习工具。理念与需求见 [docs/Personal_English_Agent_理念与需求说明.md](docs/Personal_English_Agent_理念与需求说明.md)，技术方案见 [docs/技术方案_v0.md](docs/技术方案_v0.md)。

一个对话界面，截图、打字、语音输入、附上学习资料（文本、字幕、PDF、Word、图片、音频、录屏）可以随时混用，共享同一个上下文；想练口语时切到「语音对话」，AI 的回复会读出来。界面参考 ChatGPT / Gemini：主界面就是对话，底部是 ＋（图片、文件）、输入框、🎙（语音输入）和 ◉（进入全屏语音对话，有文字时变成发送）；左上角 ☰ 打开侧边栏：新对话、搜索、GAP、复习、模板、资料和对话记录。新对话发了消息才保存。附资料时可以选「陪我聊」：AI 读过这份资料（一篇新闻、一章小说、一张报纸照片），先开个头，像读书会一样围绕它用英语和你聊，话题不再局限在那几个；也可以选「我来问」，边看边问。

**对话 → 点学习页的「📌 记录」一次整理所有未记录的对话，提炼出 GAP → GAP 列表 / 翻卡复习 / 按模板导出**

## 运行

需要 Python 3.12+。

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env          # 然后编辑 .env，配置模型
.\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

电脑浏览器打开 <http://127.0.0.1:8000>。

**手机访问**：手机和电脑连同一个 WiFi，打开 `http://<电脑的局域网 IP>:8000`（在 PowerShell 运行 `ipconfig` 查看 IPv4 地址）。第一次启动时，Windows 防火墙会询问是否允许 Python 访问网络，选择允许“专用网络”。

**手机不在同一网络时（公网访问）**：在 `.env` 里设置 `ACCESS_PASSWORD`，然后双击 `tunnel.bat`。它会启动服务，并用 [Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/do-more-with-tunnels/trycloudflare/) 生成一个 `https://xxx.trycloudflare.com` 网址，手机在任何网络下打开它、输入密码即可。需要先安装 cloudflared（`winget install Cloudflare.cloudflared`）。每次启动网址都会变化；关闭窗口即停止公网访问。

## 配置模型

编辑 `.env`。模型名使用 [LiteLLM](https://docs.litellm.ai/docs/providers) 格式 `<厂商>/<模型>`，**模型必须支持看图**。

| 厂商 | 配置示例 |
|---|---|
| 演示模式 | `LLM_MODEL=mock`（默认，AI 回复为假数据，用于试流程） |
| Claude | `LLM_MODEL=anthropic/claude-sonnet-5-5`，`LLM_API_KEY=sk-ant-...` |
| 通义千问 | `LLM_MODEL=openai/qwen-vl-max`，`LLM_API_KEY=sk-...`，`LLM_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1` |
| 其他 OpenAI 兼容接口 | `LLM_MODEL=openai/<模型名>` + `LLM_API_KEY` + `LLM_API_BASE` |

修改后重启服务生效。

## 测试

```powershell
.\.venv\Scripts\python -m pytest -q
```

测试使用演示模式，不调用真实模型。

## 目录

```text
app/
  main.py        接口：对话（流式）、语音、记录、GAP、复习、模板与导出
  prompts.py     各环节的提示词（调教 AI 行为主要改这里）
  extract.py     “记录”流程：提炼 语言单元 → GAP → 遭遇，判重与升级
  correct.py     纠错：把错误和不地道之处直接标在用户原句上
  manage.py      GAP 管理：合并、改名、撤销记录
  schedule.py    间隔复习规则
  review.py      复习作答的 AI 判卷
  voice.py       语音对话的分句与录音保存
  tts.py         语音合成（含流式）
  templating.py  模板引擎：内置模板、AI 补全字段、网页 / Markdown / Excel 输出
  materials.py   学习资料：字幕 / PDF / Word 解析、音频转写、AI 备课、原句定位
  clips.py       从音频资料里截原句的原声片段（词级时间戳识别），听力卡复习时播放
  weave.py       对话中顺带复习：AI 在话题自然经过时给你用上旧 GAP 的机会，记录时判断有没有自己用对
  llm.py         模型适配层（LiteLLM）与演示模式
  models.py      数据模型
static/          手机优先的单页前端（原生 JS）：app.js 主体，templates.js 模板与导出，materials.js 学习资料
data/            本地数据库与上传的文件（不进 git）
```

## 已知限制

- 单用户，没有账号体系；手机访问需要 tunnel.bat 生成的 https 地址。
- 模板还原的是笔记的结构（有哪些部分、顺序、名称、强调），分栏、颜色等版式还原不了。
- 导出暂不支持 Word 和 Anki，等有用户反馈再做。
- 学习资料由用户自己提供（文稿、字幕、音频或录屏），系统不访问、不下载视频网站的内容；音频和录屏限 30 分钟、200MB。声音在浏览器里提取（电脑版 Edge 已验证 mp4、mov、webm、mkv、m4a、mp3），原音频按 1 分钟一段保留；记录 GAP 时用 `fun-asr-realtime` 找到原句并截出原声（约 0.02 元/分钟，只识别涉及的那一分钟），删除资料时原音频和片段一起删除。
- PDF / Word 只读文字：扫描版 PDF（整页是图片）和老的 .doc 读不了。
- 一段对话可以挂多份资料，只有最近附上的那份把原文全文发给模型，更早的只发备课笔记；资料越长，每轮对话越贵、越慢。

## 测试服务器

只用于内部测试真实流程（手机、真实网络），所有人共用一个访问密码、共用一份数据。

- 访问：`https://<服务器 IP>`，Let's Encrypt 的 IP 证书（短期证书，约 6 天，服务器每天检查两次自动续期），输入 `.env` 里的访问密码。
- 结构：Nginx（80 只做证书验证和跳转，443 HTTPS 反向代理，关闭缓冲以支持流式回复）→ uvicorn（systemd 服务 `mindgap`，只监听 127.0.0.1:8000）。
- 目录：代码 `/opt/mindgap/app`，数据 `/opt/mindgap/data`，备份 `/opt/mindgap/backups`（每天 4 点，保留 14 天）。
- 更新：本机执行 `bash scripts/deploy.sh`（需要 SSH 别名 `mindgap`）。只发布已提交的版本；服务器先备份，再换代码、重启，启动失败自动换回旧版本。
- 看日志：`ssh mindgap journalctl -u mindgap -f`
