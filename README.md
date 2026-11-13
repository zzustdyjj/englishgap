# Saturn English

**让英语学习自然发生在每一次对话里。**

Saturn English 是一位把学习融入日常交流的 AI 英语私教。你可以聊今天的经历、讨论感兴趣的话题，也可以随手问一句没听懂的英语。AI 在交流中发现薄弱点，结合语境解释、自动记录，再在后续聊天中创造练习机会。

不用中断聊天去记笔记，不用聊完再整理错题，也不用另排复习计划。你把精力留给理解、回想和表达，AI 负责持续跟进。

## 下载与开始使用

- **[下载 Android 安装包 · Saturn English 1.0.9](https://github.com/zzustdyjj/englishgap/releases/download/v1.0.9/SaturnEnglish-1.0.9.apk)**
- [版本说明与校验文件](https://github.com/zzustdyjj/englishgap/releases/tag/v1.0.9)
- [全部发布版本](https://github.com/zzustdyjj/englishgap/releases)

这是早期测试版，支持 Android 6.0 及以上。下载后按系统提示允许本次安装；已经安装过同签名版本的用户可以直接覆盖安装，保留登录与本机设置。

1. 打开 App，用账号、密码和确认密码自行注册。
2. 保存注册时提供的恢复码，忘记密码时用它重置。
3. 开始聊天。语音使用需要麦克风权限，文字和图片也可以直接提问。
4. 如需在其他应用中截图问，开启边缘条权限，向内滑出菜单后点“截图问”。系统授权完成后会返回 App，挂上截图并开启收音。

每个账号拥有独立的聊天、GAP 库、学习资料和学习画像；同一账号可在多台设备登录。当前 APK 连接项目测试服务器，需要联网；语音、图片和提问会发送到服务器，并由配置的模型服务处理。

## 从一次纠错，到下一次自己会用

学生说出 “Wait me a minute.”，AI 结合语境解释这里需要 `for`，并把这次问题记为一条 **GAP——表达或理解中暴露出的具体薄弱点**。

之后聊到和朋友约饭，AI 创造新的使用机会，让学生自己表达 “Can you wait for me at the gate?”。系统结合独立用对、提示后答对或再次出错等表现，调整后续复习间隔。

同一个问题反复出现，会合并到同一条记录持续跟踪，连同原句与场景一起保存。

## 当前功能

- **多种输入**：语音与文字聊天、截图提问、学习资料与音频学习。
- **即时反馈**：原句纠错、表达解释与语音回复。
- **个人 GAP 库**：单词、表达、语法、发音、听力和语用分类；自动整理与重复问题合并。
- **持续练习**：聊天中复习、主动要求出题、听力原声片段与按表现调整的复习调度。
- **长期记忆**：可编辑的教学原则、自述画像与 AI 观察画像。
- **学习展示**：土星全景与近景展示、历史对话、资料管理与笔记导出。
- **消息管理**：消息旁长按菜单、单条消息移入垃圾箱，七天内可恢复。
- **Android 能力**：原生收音、后台通话、常驻边缘条与截图问；可用性仍受设备权限和系统后台策略影响。

## 版本与更新方式

App 使用 **Capacitor / Android WebView + 原生 Java 能力**，前端页面和 Python 后端运行在服务器上。

- 网页和后端的常规更新通常无需重新安装 APK。
- 原生收音、系统权限、边缘菜单等 Android 改动需要更新 APK。
- GitHub Releases 的 `v1.0.9` 标签对应此安装包的源码；`main` 包含后续开发与维护内容，不代表服务器已部署全部改动。
- 本地 `release/` 是打包输出目录，不参与 Git 提交。GitHub Releases 中的安装包需要单独上传。

## 本地运行

需要 Python 3.11+。以下为 Windows PowerShell 示例：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

浏览器打开 <http://127.0.0.1:8001>。默认 `LLM_MODEL=mock` 使用模拟回复，便于验证流程，不调用真实模型。

在 `.env` 中配置实际模型后重启服务：

| 配置 | 用途 |
| --- | --- |
| `LLM_MODEL`、`LLM_API_KEY`、`LLM_API_BASE` | 主对话模型；图片提问需要模型支持看图 |
| `VOICE_MODEL` | 支持音频输入的语音模型 |
| `TTS_PROVIDER`、`TTS_MODEL`、`TTS_API_KEY` | 回复语音合成；本地演示可使用 `browser` |
| `ORGANIZE_MODEL`、`ORGANIZE_API_KEY` | 可选的对话整理模型 |
| `ACCOUNTS_ENABLED=1` | 开启独立账户与用户数据隔离 |
| `DATA_DIR` | 数据库与上传文件的存储根目录 |
| `NIGHTLY_ORGANIZE=off` | 关闭定时整理，适用于本地调试 |

密钥只配置在本地或服务器环境中。`.env`、`data/`、APK 输出和 Android 签名文件均由 `.gitignore` 排除，不随源码公开。

## Android 开发

需要 JDK 21、Android SDK 和 Node.js。仓库已包含原生工程，无需再次执行 `cap add android`。

```powershell
cd mobile
npm ci
# 按自己的部署地址修改 capacitor.config.json 的 server.url
npx cap sync android
cd android
.\gradlew.bat assembleDebug
```

正式包使用自己的签名密钥，并通过被 Git 忽略的 `mobile/android/keystore.properties` 配置，或用环境变量 `SATURN_SIGNING_PROPERTIES` 指定配置文件。自行构建的不同签名 APK 不能直接覆盖官方安装包。

## 检查与代码结构

```powershell
python scripts/check.py
```

统一检查使用 mock 和临时数据目录，包含 Python 测试、Node 回归、JS 语法、账户隔离和静态资源检查；运行 Node 检查需要安装 Node.js。界面与真机检查见 [scripts/ui_checks/README.md](scripts/ui_checks/README.md)。

| 目录 | 内容 |
| --- | --- |
| `app/` | FastAPI 接口、账户、模型调用、GAP 提取与复习、资料和数据存储 |
| `static/` | 对话界面、语音状态、学习资料、土星展示与账户页面 |
| `mobile/` | Capacitor 配置、Android 原生录音、边缘条和截图交接 |
| `tests/` | 后端与前端逻辑回归 |
| `scripts/` | 检查、部署与素材工具 |
| `docs/` | 设计、维护说明与历史交接记录；旧记录中的版本状态可能已过时 |

维护入口：[代码结构与维护](docs/代码结构与维护.md)。

## 已知限制与反馈

当前版本仍在早期测试，语音端点判断、误打断、耳机音频和不同厂商的后台策略还在打磨。效果与响应时间也会受到模型服务和网络影响。

部分手机的“屏幕共享保护”会遮蔽相册等应用，导致截图问拿到黑图；可改为在 App 中选取图片，或从相册分享图片。系统明确禁止捕获的内容不会被绕过。

发现问题可在 [Issues](https://github.com/zzustdyjj/englishgap/issues) 中说明手机型号、App 版本、操作步骤和大致发生时间。问题附件请使用可公开的示例。
