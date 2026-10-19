# Iris English：项目概览

> **2026-10-19 接手补充：** 账户已改为自行注册、恢复码和每账户独立学习空间，旧数据归已激活的 first001；最新修改与部署以 [本轮交接](交接说明_2026-10-19_账户与本轮改动.md) 为准。本文较早的单用户登录/数据描述请结合该交接阅读。

> 写给接手或协助这个项目的 AI / 开发者。更新于 2026-10-15，对应提交 `3d7e396` 之后。
> 读完这一篇就能动手；细节去看文末列出的文档和代码。

---

## 1. 这是什么

**Iris English** 是一个"像贾维斯一样"的语音优先英语私教，安卓 App。

- 你打开 App，对着 **Iris**（私教的名字）用英语聊天就行，不用点录音键、不用记笔记。
- 聊天时暴露出来的问题叫 **GAP**（不会的词、说错的语法、不地道的表达、听不出的发音……）。
- 你说"今天就到这"，Iris 在后台用更强的模型**整理**这一天的对话：识别 GAP、分类、写笔记、安排复习、更新对你的长期记忆。
- 第二天起，Iris 在聊天里**自然地考你**之前的 GAP（"考考我"），按记忆模型决定什么时候再考。

一句话：**你只管说，脏活累活交给 Iris。** 理解、回忆、开口仍然由你完成。

> 历史：项目从同事的 MindGap（`englishlogo` 仓库）分叉出来，GAP 这个概念是本仓库作者提出的。两个项目现在完全独立，**不要动 `englishlogo` 文件夹，也不要动服务器上的 `/opt/mindgap`**。

---

## 2. 当前状态（2026-10-15）

| 部分 | 状态 |
|---|---|
| 后端（对话、整理、GAP、复习、记忆、资料、导出） | 可用，133 个测试通过 |
| 语音对话（实时语音模型 + 服务器端 TTS） | 新版已验证 OPPO 回桌面持续原生 PCM；真人通话、锁屏和耳机组合继续验收 |
| 首页"意识流"（雾 + 醒来时雾中亮起一盏光） | 刚做完，**手机上还没确认手感** |
| 左右划导航：右划抽屉、左划土星（GAP 库 3D 视图） | 可用，真机上调过几轮 |
| 安卓壳（前台服务、边缘条、沉浸状态栏、系统返回） | 1.0.5，原生控件与录音生命周期真机检查通过；等待用户体验 |
| 浅色主题、边缘条 | 已实现，边缘条待命与截图问已做真机流程检查 |
| GitHub | 已同步到 `3d7e396`；之后的提交要另外 push（部署不经过 GitHub，见第 8 节） |

---

## 3. 技术栈与架构

```
安卓 App（Capacitor 7 壳，com.mindgap.iris）
  └─ WebView 加载 https://<服务器>:8000  ← 界面和逻辑都在服务器上，改网页不用重装 App
       │
       ▼
Nginx（复用证书，监听 8000）──▶ uvicorn / FastAPI（127.0.0.1:8001，systemd 服务 englishgap）
                                   ├─ SQLite（SQLAlchemy 2）
                                   ├─ LiteLLM ──▶ 实时语音 / 聊天模型（通义千问 Omni，DashScope）
                                   ├─ LiteLLM ──▶ 整理模型（DeepSeek，只读文字）
                                   └─ DashScope TTS / ASR
```

- **后端**：Python 3.11，FastAPI + SQLAlchemy + SQLite，LiteLLM 统一调模型。conda 环境 `englishgap`（`E:\MiniConda\envs\englishgap`）。
- **前端**：原生 JS 单页应用，不用框架、不用打包工具。WebGL 手写 shader（Iris 的雾），three.js 0.160（土星，已放在 `static/vendor/`）。
- **安卓**：Capacitor 7.6，自写原生插件（Java）。JDK 用 Temurin 21（Gradle 8.11 不支持 Java 25）。
- **实时 / 异步分工**：实时语音模型**只聊天**，不调工具（低延迟）；一切"干活"都在用户结束当天对话后异步做。

---

## 4. 代码地图

### 后端 `app/`

| 文件 | 做什么 |
|---|---|
| `main.py` | 所有 HTTP 接口（约 70 个，见第 6 节）、登录中间件、安全头 |
| `config.py` | 读 `.env`（见第 7 节） |
| `models.py` | 数据表：Conversation、Message、Unit、UnitAlias、Gap、Encounter、ReviewAttempt、Material、MemoryDoc/Version、Template、AuthSession… |
| `daily.py` | 一天一个会话，凌晨 4 点（`DAY_START_HOUR`）为界 |
| `voice.py` / `llm.py` / `tts.py` | 语音对话、模型调用、语音合成 |
| `prompts.py` / `agent_default.md` | Iris 的人设和系统提示词 |
| `markers.py` | Iris 回复里的"暗号"：`[复习:12]`、`[播放:12]`、`[确认结束?]`，前端执行动作，暗号不读出来 |
| `organize.py` / `extract.py` / `weave.py` / `record_all.py` | 结束后的整理：从对话里抽 GAP、合并到已有单元、判定复习结果 |
| `taxonomy.py` | GAP 分类：6 个类别 × 5 个标签（见 5.2），和旧 `gap_type` 互转 |
| `schedule.py` | 记忆模型（见 5.3） |
| `review.py` / `correct.py` / `judge_examples.json` | 复习出题、判卷、申诉 |
| `memory.py` | 长期记忆：`agent.md`（Iris 怎么教你）+ `profile.md`（你是谁），带版本 |
| `materials.py` / `clips.py` | 学习资料（文本、PDF、Word、图片、音频），音频截原声片段 |
| `notes_xlsx.py` | 按类别导出 Excel 笔记 |
| `auth.py` | 单一访问密码，每次登录随机 token，失败锁定 |

### 前端 `static/`

| 文件 | 做什么 |
|---|---|
| `index.html` / `style.css` | 页面骨架和样式；主题（深色默认 / 浅色 / 跟随系统） |
| `app.js` | 主逻辑：页面切换、语音会话、左右划导航（`nav`）、土星层、抽屉、设置、GAP 库、历史… |
| `iris.js` | **Iris 的视觉**：全屏 WebGL 雾。见 5.4 |
| `saturn.html` / `saturn.js` | **GAP 库的 3D 视图**：土星环，一个 GAP 一块石头。放在首页的 iframe 里 |
| `materials.js` / `templates.js` | 资料页、笔记模板 |
| `fonts/serif-sc-700.woff2` | 抽屉用的思源宋体粗体子集（只含用到的字，`scripts/make_font.py` 生成） |
| `icons/` | 网页图标（`scripts/make_icons.py` 生成） |
| `solar.html` / `solar.js` | **已弃用的原型**（整个太阳系做主界面），留作参考，App 里不用 |

### 安卓 `mobile/`

| 文件 | 做什么 |
|---|---|
| `capacitor.config.json` | `server.url` 指向服务器；`appName: Iris English` |
| `MainActivity.java` | 沉浸式状态栏（把状态栏 / 导航条高度写进 CSS 变量 `--sat` / `--sab`）、系统返回交给网页（`window.irisBack()`） |
| `IrisService.java` | 麦克风前台服务 + 唤醒锁：切后台、锁屏对话不断 |
| `IrisPlugin.java` | 网页调原生：start / stop / setState / overlay / insets / barStyle |
| `EdgeService.java` / `BubbleManager.java` / `EdgeHandleView.java` | 独立于通话的常驻边缘条，内滑展开截图问、直接聊等菜单 |
| `CaptureActivity.java` / `ScreenCaptureService.java` / `NativeMicrophone.java` | 获取当前软件的一帧并自动开麦；独立任务保护原画面，原生 PCM 维持后台收音 |
| `res/` | 图标、启动画面（深色底 + 白鸢尾）、通知栏小图标 `ic_stat_iris` |

### 其他

- `tests/test_flow.py`、`tests/test_iris.py`：pytest，113 个。
- `scripts/deploy.sh`：部署（见第 8 节）。`scripts/make_icons.py`、`scripts/make_font.py`：生成图标和字体。
- `docs/`：设计文档（见第 10 节）。

---

## 5. 核心设计

### 5.1 一天的流程

1. 打开 App：首页是**沉睡的 Iris**，满屏缓慢流动的雾，最近两三天整理出的 GAP 摘要在雾里浮现、淡去。
2. 点一下雾（或点某条摘要）：Iris 醒来，直接开口（点了摘要就寒暄一句后问那一条）。
3. 一直用语音聊；需要时可以打字、发图、引用资料。
4. 说要结束：Iris 回 `[确认结束?]`，弹出"结束并开始整理？"。
5. 确认后后台整理：识别 GAP → 分类 → 合并 → 判定当天被考到的 GAP → 更新记忆模型 → 更新 `profile.md`。
6. 同一天再点 Iris 还能接着聊；第二天开新会话。

### 5.2 GAP 分类

- **类别**（学的是什么）：单词、表达、语法、发音、听力、语用。
- **标签**（卡在哪）：不懂、说不出、说错、不地道、分不清。"说错 / 不地道"只针对口语；书面语按标准用法。
- 以美式英语为准。一个 GAP 只属于一个类别。

### 5.3 记忆模型（`app/schedule.py`）

不用固定的 1→3→7 天，每条 GAP 有自己的：

- **稳定度 S**（天）、**难度 D**（1～10），回忆概率 R = 0.9^(t/S)，R 降到 0.9 就该复习。
- 初始 S：主动问过并当场练对 4 天，问过 2 天，随口说错 1 天。
- 每次回忆按质量更新 S：聊天里**自己用对**（没人提示）×3.5 > 被问到答对 ×2.5 > 提示后答对 ×1.3 > 答错 ×0.3。同一天重复只涨一小部分。
- **已解决**：S ≥ 90 天，或者在两个不同的日子里都自己用对了。
- 复习方式是**在对话里口头考**（"考考我"），不是卡片。`pick()` 会交错不同类别。
- 数值是初始猜测，等有真实数据再校准。

### 5.4 界面：意识流

- **首页**：全屏 WebGL 雾（`iris.js`）。醒来有两种样子（设置 → 外观可切）：
  - **雾中的光**（默认）：雾不收拢，雾的深处亮起一盏光，照亮周围的雾。在听：光凑近、跟着你的音量胀缩；在想：光变暗、雾绕着它打旋；在说：光一明一暗。今天说过的词在光里漂着，说错的词带青色微光。
  - **凝成一团**：雾聚成一个球（最早的做法）。
- **三处是同一片雾**：**右划**拉出功能抽屉（毛玻璃），**左划**进土星（GAP 库）。拖动时前景跟手，雾只走三成（视差），往土星那边雾慢慢变暗、沉进深空。松手过半就过去，快甩也算。
- **土星页**：环里一个 GAP 一块石头。颜色 = 类别，越亮 = 记得越牢，今天到期的会一胀一缩地发光。按住土星 / 环拖动是转它；在旁边的星空里或屏幕左三成往右划是回 Iris。点石头弹出卡片，可以"和 Iris 聊这个"。
- **抽屉**：Iris（鸢尾花图标）、GAP 库、资料、库状态、历史、设置。选中项变亮，后面一点暖光，没有色块。
- **边缘条**：回到桌面或其他 App 时保留一条安静的暖光；向内滑动唤出“截图问 / 直接聊 / 回到 App”。截图成功后自动收音，结束通话回待命。设置可关闭常驻；闲置不录音、不捕获屏幕。
- 设计原则：慢 = 稳重；边界不要太清晰（神秘感）；能用手势就不用按钮；文字可以一键隐藏。

---

## 6. 主要接口（`app/main.py`）

| 分组 | 接口 |
|---|---|
| 登录 | `GET/POST /login`、`POST /api/logout` |
| 今天的会话 | `GET /api/today`、`POST /api/conversations/{id}/end`、`GET /api/conversations/{id}/organize`、`POST /api/conversations/{id}/opener`（可带 `gap_id`） |
| 对话 | `POST /api/conversations/{id}/messages[/stream]`、`POST /api/conversations/{id}/voice[/stream]`、`POST /api/tts[/stream]` |
| 按天 | `GET /api/days`、`POST /api/days/{day}/organize`、`GET /api/library/calendar` |
| GAP | `GET /api/gaps`、`PATCH/DELETE /api/gaps/{id}`、`GET /api/gaps/{id}/card`、`GET /api/home/recall`（首页漂浮的摘要） |
| 复习 | `GET /api/review/next`、`POST /api/review/{gap_id}/answer`、`.../self`、申诉 `.../dispute` |
| 记忆 | `GET /api/memory`、`PUT /api/memory/{key}`、版本和恢复 |
| 资料 | `GET/POST /api/materials`、音频 / 图片上传、重试、删除 |
| 导出 | `GET /api/export[/preview]`（Excel） |
| 状态 | `GET /api/status`、`GET /api/overview` |

流式接口用 SSE；回复里的暗号以 `marker` 事件单独发给前端，正文里已经去掉。

---

## 7. 配置（`.env`，模板见 `.env.example`）

| 变量 | 说明 |
|---|---|
| `LLM_MODEL` / `LLM_API_KEY` / `LLM_API_BASE` / `LLM_EXTRA_BODY` | 聊天模型（LiteLLM 格式）。`mock` = 演示模式，不调真实模型（测试用这个） |
| `VOICE_MODEL` | 实时语音模型 |
| `TTS_PROVIDER` / `TTS_MODEL` / `TTS_VOICE` | `dashscope` 服务器合成，或 `browser` 设备朗读 |
| `ASR_MODEL` | 从音频资料截原声片段 |
| `ORGANIZE_MODEL` / `ORGANIZE_API_KEY` / `ORGANIZE_TEXT_ONLY` | 整理模型（DeepSeek），不填就用 `LLM_MODEL` |
| `ACCESS_PASSWORD` | 访问密码，空 = 不需要登录（只在本机测试时） |
| `DATA_DIR` | 数据库和上传文件的目录 |
| `DAY_START_HOUR` | 一天从几点算，默认 4 |

**密钥只放在 `.env`**（已在 `.gitignore`），不能写进代码、文档、提交或聊天。

---

## 8. 运行、测试、部署

```bash
# 本地运行（Windows，conda 环境 englishgap）
cd E:\Project\englishgap
E:\MiniConda\envs\englishgap\python.exe -m uvicorn app.main:app --port 8001

# 测试（不调真实模型）
E:\MiniConda\envs\englishgap\python.exe -m pytest -q

# 部署到测试服务器（只发布已提交的内容：git archive HEAD → ssh → /opt/englishgap/bin/release.sh）
bash scripts/deploy.sh
```

- **服务器**：阿里云 ECS，SSH 别名 `mindgap`。本项目在 `/opt/englishgap`，独立用户，systemd 服务 `englishgap`（127.0.0.1:8001），Nginx 在 8000 端口反代。每天 4:30 备份。同一台机器上的 `/opt/mindgap`、443 端口是同事的项目，**不要碰**。改服务器配置前先问用户。
- **部署不经过 GitHub**：`deploy.sh` 把本地最新提交直接传到服务器。所以服务器总是和本地一致，GitHub 需要另外 push。**先提交再部署**，没提交的改动不会被带上去。
- **改网页**：部署后重开 App 就生效。**改安卓原生部分**（图标、名字、启动画面、Java）：要重新打 APK 并安装。

### 打 APK

```bash
cd mobile/android
JAVA_HOME="C:/Program Files/Eclipse Adoptium/jdk-21.0.12.101-hotspot" ./gradlew assembleDebug
# 产物：app/build/outputs/apk/debug/app-debug.apk，习惯复制到 release/IrisEnglish-debug.apk（release/ 不进 git）
```

- Gradle 用阿里云 / 腾讯镜像（`mobile/android/mirrors.gradle`）。SDK 在 `%LOCALAPPDATA%\Android\Sdk`。
- 包名 `com.mindgap.iris` 不要改：改了就成了另一个 App，用户数据和权限都没了。
- Git Bash 里调 `adb` 要加 `MSYS_NO_PATHCONV=1`，否则路径会被改坏。
- 改了资源后 Gradle 偶尔判断成"已是最新"（几秒就打完），不放心就 `./gradlew clean assembleDebug`。

---

## 9. 约定与注意

- **Git**：作者身份 `zzustdyjj <zxc2159nhxw@gmail.com>`，仓库 `github.com/zzustdyjj/englishgap`（私有）。push 前先问用户；在 Claude Code 里 push 常被权限检查拦下，用户自己用 `!` 运行或在 VSCode 里点同步。
- **代码风格**：注释和界面文字用中文，说"为什么"；跟周围代码保持一致；前端不引框架。
- **改 Python 的小技巧**：长补丁写成 `.py` 文件再运行，别在 bash heredoc 里塞复杂的引号和反斜杠。
- **截图验证**：用 Playwright + 本机 Edge（`channel="msedge"`），启一个 `LLM_MODEL=mock`、`ACCESS_PASSWORD=` 的临时服务器。Windows 上 8794 端口被系统保留，用 8793 之类。
  - 手动 `Iris.setMode()` 前先 `clearInterval(voiceTimer)`，否则 `app.js` 每 120ms 会按真实状态把它改回去。
  - 触摸相关的 bug 要用真实触摸事件测（CDP `Input.dispatchTouchEvent` + `has_touch`），鼠标测不出 `touch-action` 的问题。
- **iframe**：土星页嵌在首页的 iframe 里，所以安全头是 `X-Frame-Options: SAMEORIGIN`。iframe 里的拖动坐标要用 `screenX`（层本身在跟着手指移动）。
- **字体**：国内手机访问不了 Google Fonts。抽屉字体是自带的子集，抽屉里加新中文字要重跑 `scripts/make_font.py`。

---

## 10. 待办和已知问题

- [ ] 用户继续体验最新 APK：Saturn English 名称、土星图标和悬浮窗；系统返回手势边界仍需观察。悬浮窗控件已做原生真机检查。
- [ ] "雾中的光"在手机上调手感（亮度、大小、反应幅度都是凭感觉定的）。
- [ ] 轮换模型 API key（以前在对话里暴露过），换完把新 `.env` 传到服务器。
- [ ] `schedule.py` 判断"同一天"用的是午夜，App 其他地方用凌晨 4 点，两者不一致（深夜 11 点和凌晨 1 点各复习一次会被算成两天）。
- [ ] 浅色主题、悬浮球用户还没确认。
- [ ] 抽屉里的功能页（资料、库状态、历史、设置）还是普通列表页，可以再做得更有意识流的感觉。
- [ ] 以后可能把网页打包进 APK（打开更快、没网也能看到界面），开发期先保持从服务器加载。
- [ ] 一些旧文档里还写着 MindGap。
- 想法备忘：每晚让 AI 选一个主题，第二天 Iris 用它开场。

---

## 11. 文档索引（`docs/`）

| 文档 | 内容 |
|---|---|
| `设计方案_v1_语音优先的Iris.md` | **最重要**：当前产品设计的所有结论（实时 / 异步、分类、记忆模型、暗号、界面） |
| `Personal_English_Agent_理念与需求说明.md` | 最初的理念 |
| `技术方案_v0.md`、`项目现状说明_2026-10-10.md` | 早期实现，历史参考 |
| `交接说明_2026-10-14.md` | 10-14 的交接记录 |
| `安卓App打包说明.md` | 安卓壳的来龙去脉 |
| `新会话说明.txt` | 新开会话时怎么启动服务 |
