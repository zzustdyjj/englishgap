# MindGap

围绕真实 GAP 的个人英语学习工具：**你只管说，脏活累活交给 Iris。** 设计见 [docs/设计方案_v1_语音优先的Iris.md](docs/设计方案_v1_语音优先的Iris.md)，最初的理念见 [docs/Personal_English_Agent_理念与需求说明.md](docs/Personal_English_Agent_理念与需求说明.md)。

- **打开就是沉睡的 Iris**：一团流动的渐变液体，里面沉着今天说过的词。点一下她醒来，直接开口说（免按键），说完停一下自动发送，她说话时开口可以打断。你说的词像墨滴一样落进液体，说错的词带一点微光。字幕默认不显示（练听力），点一下屏幕可以打开。
- **一天一个会话**（凌晨 4 点为界）：中途离开回来接着聊；点「结束」或说“结束”并确认后，后台用整理模型（可以是 DeepSeek）读完整段对话，把 GAP 分类入库，判定复习结果，更新你的画像。不发通知，在「库状态」日历里看：绿色已入库，红色还没整理或整理失败。
- **GAP 分类**：类别（单词 / 表达 / 语法 / 发音 / 听力 / 语用）+ 卡在哪（不懂 / 说不出 / 说错 / 不地道 / 分不清）。以美式标准口语为准。
- **复习**：说“考考我”，Iris 一条条问，旁边浮出卡片（答完才展开答案）；平时聊天里也会自然地给你用上旧 GAP 的机会。每条 GAP 有自己的记忆稳定度：聊天中自己用对了涨得最多，被问到答对其次，提示后答对再次，答错或又犯了就下降。
- **长期记忆**：Iris 的人设和教学原则（相当于 agent.md）、你自己写的画像、Iris 观察到的画像，每次对话都会读到，都能在「设置」里改、看历史版本。
- 打字、截图、引用资料（文章、小说、报纸照片、课程录音）在 ⌨ 打字页里，和语音是同一个会话。GAP 库、资料、库状态、历史、设置在左上角 ☰ 里。导出 Excel 每个类别一张表。

## 运行

需要 Python 3.11+。这台电脑用 conda 环境 `englishgap`（见 [docs/新会话说明.txt](docs/新会话说明.txt)）：

```powershell
conda activate englishgap
pip install -r requirements.txt
copy .env.example .env          # 然后编辑 .env，配置模型
python -m uvicorn app.main:app --port 8001
```

电脑浏览器打开 <http://127.0.0.1:8001>。（8000 留给同事的 englishlogo，两个可以同时开。）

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
| 整理模型（可选） | `ORGANIZE_MODEL=deepseek/deepseek-chat`，`ORGANIZE_API_KEY=sk-...`；不填就用 `LLM_MODEL` |

修改后重启服务生效。

## 测试

```powershell
python -m pytest -q
```

测试使用演示模式，不调用真实模型。

## 目录

```text
app/
  main.py        接口：今天的会话、对话（流式）、语音、结束与整理、库状态、长期记忆、GAP、导出
  prompts.py     各环节的提示词（调教 AI 行为主要改这里）
  agent_default.md  Iris 的人设和教学原则（默认版，用户可以在设置里改）
  daily.py       一天一个会话（凌晨 4 点为界）
  organize.py    结束后的异步整理：识别 GAP、判定复习、更新画像
  taxonomy.py    GAP 分类：类别 + 卡在哪，和旧 gap_type 的换算
  memory.py      长期记忆：人设、画像（含历史版本）、长会话压缩成摘要
  markers.py     Iris 回复里的暗号：[复习:编号]、[播放:编号]、[确认结束?]
  notes_xlsx.py  导出 Excel：每个类别一张表
  extract.py     整理流程：提炼 语言单元 → GAP → 遭遇，判重与升级
  correct.py     纠错：把错误和不地道之处直接标在用户原句上
  manage.py      GAP 管理：合并、改名、撤销记录
  schedule.py    记忆模型（稳定度、难度）和挑题
  review.py      复习作答的 AI 判卷
  voice.py       语音对话的分句与录音保存
  tts.py         语音合成（含流式）
  templating.py  模板引擎：内置模板、AI 补全字段、网页 / Markdown / Excel 输出
  materials.py   学习资料：字幕 / PDF / Word 解析、音频转写、AI 备课、原句定位
  clips.py       从音频资料里截原句的原声片段（词级时间戳识别），听力卡复习时播放
  weave.py       对话里的复习：织入聊天、“考考我”专门复习，整理时判定结果
  llm.py         模型适配层（LiteLLM）与演示模式
  models.py      数据模型
static/          手机优先的单页前端（原生 JS）：iris.js Iris 的液体和词语，app.js 主体，templates.js 模板与导出，materials.js 学习资料
mobile/          安卓外壳（Capacitor），还没打包，见 docs/安卓App打包说明.md
prototypes/      独立的演示页（Iris 意识流原型）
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

只用于内部测试真实流程（手机、真实网络），共用一个访问密码、一份数据。和同事的 englishlogo 在同一台阿里云上，但完全隔离。

- 访问：`https://47.96.26.185:8000`（Let's Encrypt 的 IP 证书，和同事的站点共用，服务器每天自动续期），输入 `.env` 里的访问密码。
- 结构：Nginx 监听内网 `172.17.173.148:8000`（同事的服务占着 `127.0.0.1:8000`，所以不能监听全部地址）→ uvicorn（systemd 服务 `englishgap`，只监听 127.0.0.1:8001）。阿里云安全组要放行 TCP 8000。
- 目录：代码 `/opt/englishgap/app`，数据 `/opt/englishgap/data`，备份 `/opt/englishgap/backups`（每天 4:30，保留 14 天）。
- 更新：本机执行 `bash scripts/deploy.sh`（需要 SSH 别名 `mindgap`）。只发布已提交的版本；服务器先备份，再换代码、重启，启动失败自动换回旧版本。
- 看日志：`ssh mindgap journalctl -u englishgap -f`
- 同事的 mindgap 在 `/opt/mindgap`、443 端口、服务名 `mindgap`，这边的脚本都不碰它。
