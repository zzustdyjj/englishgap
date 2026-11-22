# Saturn English App 代码地图

供接手主线开发的 Claude 使用。核对日期 2026-11-21，北京时间。

| 项目 | 接手时的状态 |
| --- | --- |
| 主工作目录 | `E:\Project\englishgap`，分支 `main`，本文件基于 `ff0bc94` |
| 另一开发者的目录 | `E:\Project\englishgap-mma`，分支 `codex/mma-development`，核对时为 `e78ee9e` |
| 线上 | 只读核对到 `stable`、`first001`、`mma` 三个服务均运行 `ff0bc94` 的发布目录，认证路由仍分通道 |
| Android | 仓库中的 APK 版本配置为 1.0.9，包名 `com.saturn.english`。手机实际安装版本以真机为准 |
| 首要待办 | 原句纠错显示偏慢。见下文「接手后的第一个问题」 |

产品围绕 **日常聊天 → 发现英语 GAP → 夜间整理 → 回看与复习** 运转。GAP 是用户在真实交流中显现的学习问题，可能来自主动提问、表达困难或纠错证据。

## 1. 从哪里开始读

1. [AGENTS.md](../AGENTS.md) 是工作目录、账号隔离和发布约定。里面有多个时期的记录，发布时结合当次授权和运行服务核对。
2. [static/index.html](../static/index.html) 是 App 的实际页面壳，[static/app.js](../static/app.js) 管理页面、对话、收音和播放状态。页面和脚本是原生 HTML/CSS/JS。
3. [app/main.py](../app/main.py) 是 FastAPI 主入口。[app/models.py](../app/models.py) 定义学习数据，[app/serializers.py](../app/serializers.py) 将其转换成前端使用的格式。
4. Android 从 [mobile/capacitor.config.json](../mobile/capacitor.config.json) 加载远程站点。调页面和 API 从 `static/`、`app/` 入手，调原生收音、边缘条或系统截图从 `mobile/android/` 入手。

```mermaid
flowchart LR
    A["Android WebView / 浏览器"] --> R["Nginx + 账号通道路由"]
    R --> H["FastAPI HTTP / SSE"]
    R --> W["实时语音 WebSocket"]
    H --> T["文字、截图、资料问答"]
    W --> V["转写、接话判断、原生语音"]
    T --> D[("账户内 SQLite 与附件")]
    V --> D
    T --> C["原句纠错"]
    V --> C
    C --> D
    D --> N["夜间 GAP 发现与校验"]
    N --> D
    D --> G["GAP 库、土星、复习"]
```

## 2. 功能到代码入口

| 功能或现象 | 客户端入口 | 后端与主要检查点 |
| --- | --- | --- |
| 首页、侧边栏、返回键、历史 | [app.js](../static/app.js) 的 `showPage`、`loadToday`、`loadDrawerHistory`、`openDay`，[interaction.js](../static/interaction.js)，[style.css](../static/style.css) | `GET /api/today`、`GET /api/conversations`、`GET /api/conversations/{conv_id}` 在 [main.py](../app/main.py)。学习日由 [daily.py](../app/daily.py) 定义，默认凌晨 4 点换日 |
| 文字聊天、截图问、录音转文字 | [app.js](../static/app.js) 的 `submitComposer`、`sendText`、`readEvents`；短录音转写后填入输入框 | `POST /api/conversations/{conv_id}/messages/stream` → `send_message_stream` → `_chat_history` → [omni_output.py](../app/omni_output.py) 的 `message_events`；短录音走 `POST /api/transcribe` |
| 实时通话、续说、抢话、断线 | [app.js](../static/app.js) 的 `openLiveVoice`、`liveVoiceEvent`、`liveFrame`；[live-voice.js](../static/live-voice.js) 管连接、重连和控制消息 | `/api/conversations/{conv_id}/voice/live` 从 [realtime_voice.py](../app/realtime_voice.py) 的 `install` 进，[realtime_voice_intent.py](../app/realtime_voice_intent.py) 接管正式接话流程 |
| 原句红线、替换建议、蓝色批注 | [app.js](../static/app.js) 的 `renderCorrected`、`sendText` 和 `liveVoiceEvent` | [correct.py](../app/correct.py) 的 `needs_check`、`check`、`locate`，[prompts.py](../app/prompts.py) 的 `CORRECT_SYSTEM`，[llm.py](../app/llm.py) 的 `complete`。结果写回 `Message.correction` |
| 回答里的 GAP 标签和补充说明 | [app.js](../static/app.js) 接收 `learning_note`，更新匹配的回答气泡 | [learning_notes.py](../app/learning_notes.py) 的 `generate`、`analyze`。回答完成后分析实际回答，默认配置模型 `qwen-flash`，结果写入 `Message.learning_note` |
| 重写、删除、恢复、原声重播 | [message-actions.js](../static/message-actions.js) 和 [app.js](../static/app.js) 管轻点操作、原位编辑和垃圾箱；原声取消息的 `audio_url` | [api/trash.py](../app/api/trash.py)、[message_rewrite.py](../app/message_rewrite.py)、[trash.py](../app/trash.py)。重写替换选中一轮并撤销其学习证据，后续轮次保留。垃圾箱按 7 天期限清理 |
| GAP 库、原文跳转、按日期浏览 | [app.js](../static/app.js) 的 `loadGaps`、`renderLibraryGap`、`loadLibrary` | `GET /api/gaps`、`GET /api/gaps/{gap_id}/card`、`GET /api/library/calendar` 在 [main.py](../app/main.py)；[serializers.py](../app/serializers.py) 的 `_gap_card_out` 给出类型、标题、内容、图片和语境入口 |
| 日期复习 | 侧边栏「复习」→ [grouped-review.js](../static/grouped-review.js) → [core/review-engine.js](../static/core/review-engine.js) | [api/grouped_review.py](../app/api/grouped_review.py) 的 `GET /api/review/grouped` 负责出牌数据，批次和滑动反馈由当前设备浏览器保存 |
| 聊天中练旧 GAP、主动要求出题 | 聊天与精听共用原有对话入口，[app.js](../static/app.js) 的 `loadReview` 负责旧复习入口 | [gap_learning/opportunities.py](../app/gap_learning/opportunities.py)、[gap_learning/evidence.py](../app/gap_learning/evidence.py)、[weave.py](../app/weave.py)、[review.py](../app/review.py)、[schedule.py](../app/schedule.py)。`_chat_history` 组装教学和复习候选提示 |
| 学习资料、字幕、音视频精听 | [materials.js](../static/materials.js)、[listening.js](../static/listening.js)、[tutor-player.js](../static/tutor-player.js) | `/api/materials*` 在 [main.py](../app/main.py)；[materials.py](../app/materials.py) 解析资料与分段转写，[clips.py](../app/clips.py) 定位并截取可复用原声，[api/tutor_audio.py](../app/api/tutor_audio.py) 提供句子音频 |
| 私教设置、画像、导出 | [app.js](../static/app.js) 的 `loadSettings`、[templates.js](../static/templates.js) | [memory.py](../app/memory.py)、[api/memory.py](../app/api/memory.py) 和 [tutor/](../app/tutor/) 负责教学原则、画像和教学适配；[api/templates.py](../app/api/templates.py)、[templating.py](../app/templating.py)、[exports.py](../app/exports.py) 管导出模板与渲染 |
| 土星全景、近景、第三视图 | [app.js](../static/app.js) 的 `saturnMount` → [saturn.html](../static/saturn.html) 与 [saturn.js](../static/saturn.js) → 第三视图 [saturn-constellation.html](../static/saturn-constellation.html) | 全景、近景从 `/api/gaps` 和日历接口取数据。第三视图是独立绘制的展示，详细语法树仍在本地原型阶段 |
| 登录、注册、恢复、退出 | [accounts.html](../static/accounts.html)、[accounts.js](../static/accounts.js)、[account-transport.js](../static/account-transport.js) | [accounts.py](../app/accounts.py) 的 `/api/account/*` 与 `AccountMiddleware`；[tenant.py](../app/tenant.py) 管当前账号及数据目录 |

## 3. 两条对话链路

### 文字与截图

1. `sendText()` 发 multipart 请求，主路径先保存用户原句及附件，随后 `_chat_history()` 组装记忆、资料、对话和必要的教学上下文。
2. `omni_output.prepare()` 只带请求上下文中最近一次上传的整组图片。用户发文字追问时默认沿用这组图，明确指向未附上的旧图时提示重传。图片归属有过串图问题，改这里时同时核对新图提问与旧图续问。
3. `message_events()` 用 SSE 回传 `user`、`delta`、`pcm`、`done`，并回传独立的 `correction` 与 `learning_note`。主回答走 Omni 原生音频，存完整音频以供之后朗读。没有音频的旧消息允许静默。
4. Android 截图或录音转文字最终使用同一文字提交路径。开着实时通话发截图时，看前端 `resumeLiveAfterImage()` 和相关静音恢复。主路径拒绝把图片消息里的录音文件与文字一起送进该接口。

### 实时语音

1. 前端连接 `voice/live` 并发送 PCM 帧，Android 可由原生录音输入。WebSocket 完成 Origin 和账号验证后，根据开关选择 `IntentBridge`、`Bridge` 或冻结基线。排查之前先确认命中的是哪条路径。
2. 当前线上主路径由 [voice_utterance.py](../app/voice_utterance.py) 与 `IntentBridge.handle_input_event()` 合并声学分段，转写预览可以先到。同一轮续说沿用消息身份并更新版本。草稿先保存为 `kind=incomplete`。
3. `IntentBridge.judge_turn()` 经 [tutor/jev_choice.py](../app/tutor/jev_choice.py) 的 `DirectChoiceJudge` 提交近期上下文和本轮片段。端砚的提示词在 [tutor/inkstone_prompt.py](../app/tutor/inkstone_prompt.py)，当前线上接话判断使用 `intern-decision-4b`。允许接话时启动纠错并准备回答。一般等待可以复核，明确要求等待会继续等用户。准入还经过 `intent_ack` 与 `commit_input()`。
4. `Bridge` 管 Omni 的 WebSocket、PCM、播放状态、保存与结束事件。[voice_interruption_gate.py](../app/voice_interruption_gate.py) 处理播放期间的打断。助手正在播报时模拟「嗯」和真正抢话，是调整这块时两组不同的回归输入。
5. 改异步事件时检查 `turn`、`revision`、消息是否被删除及 `response_owner`。前端和后端都要拒收上一轮的迟到音频与错误匹配的批注。工具代码仍在 [tutor/](../app/tutor/)，当前 `IntentBridge.turn_tools()` 返回空列表。

## 4. GAP 与复习的数据流

| 数据 | 用途 |
| --- | --- |
| `Conversation → Message` | 每天的会话与消息。原句、附件、批注、回复学习提示都挂在对应消息上 |
| `Unit → Gap → Encounter` | 规范化学习单元、某项具体学习困难及每次遇到的上下文。日间聊天学习证据与预约也有独立表，见 [gap_learning/models.py](../app/gap_learning/models.py) |
| `GapCard`、`gap_agent_days` | 简洁展示卡片与夜间导入回执。来源和白天答案引用用消息 ID 与版本核对，支持重复运行同一天 |
| `ReviewAttempt` 与浏览器复习进度 | 服务端的原有复习记录保存在数据库；侧边栏日期复习在客户端消费卡片、继承可用的历史调度信息，之后的翻卡与评分用按账号隔离的 `localStorage`，目前不同设备分别保存 |

**夜间整理**由 [organize.py](../app/organize.py) 启动后台处理。[night_gap_scope.py](../app/night_gap_scope.py) 判断账号、通道、启用日期及独立目录。覆盖日期走 [night_gap_job.py](../app/night_gap_job.py) → [gap_night_harness.py](../scripts/night_gap/gap_night_harness.py) → [gap_discover_day_compact_v2.py](../scripts/night_gap/gap_discover_day_compact_v2.py) 的发现阶段，再走 [gap_two_step_agent.py](../scripts/night_gap/gap_two_step_agent.py) 校验。夜间输入包括该日对话与归属明确的图片，候选答案通过 [gap_daytime_answers.py](../scripts/night_gap/gap_daytime_answers.py) 引用白天实际回答。完整报告和输入快照通过校验后，[gap_card_import.py](../app/gap_card_import.py) 在账户事务内写库。旧日或既有功能还会经过 [record_all.py](../app/record_all.py) 和 [extract.py](../app/extract.py)。

**日期复习**按首次学习日分组，默认排第 1、3、7、15、30 天，后续进入维护间隔。每天最多展示六个学习日期，每组只放到期卡。翻开答案就计本次完成进度，左滑「记得」在常规复习中跳过一档，右滑「还不熟」在有空间时加一次次日回顾。整批翻完才能进入下一批，跨天可以接着上次进度。听力卡需要原声音频。学习日凌晨 4 点分界，日期复习界面的「今天」用北京时间日历日；改日期逻辑前分别检查 [daily.py](../app/daily.py) 和 [grouped-review.js](../static/grouped-review.js)。

**星图分类**现有业务分类入口是 [taxonomy.py](../app/taxonomy.py) 和 [grammar_points.py](../app/grammar_points.py)。当前电脑上可展开的分类树在 `output/gap-taxonomy/index.html`，目录数据在同目录 `catalog.txt`。这是 Git 忽略的本地原型，换机器接手需要另带源文件。已讨论的方向是用书籍级目录补齐语法知识点，个人 GAP 挂在可单独复习的末端。现有线上土星第三视图可以从上表定位。

## 5. Android、版本与账户

- **页面更新**从服务器加载。后端 [assets.py](../app/assets.py) 计算 `/api/version` 的前端标识，`static/app.js` 在恢复前台时检查刷新。Android 原生能力变更走 [build.gradle](../mobile/android/app/build.gradle) 与 APK 打包，参考 [安卓打包说明](安卓App打包说明.md)。
- **原生入口**在 [MainActivity.java](../mobile/android/app/src/main/java/com/mindgap/iris/MainActivity.java)，由 [IrisPlugin.java](../mobile/android/app/src/main/java/com/mindgap/iris/IrisPlugin.java) 桥接 [NativeMicrophone.java](../mobile/android/app/src/main/java/com/mindgap/iris/NativeMicrophone.java)、[AudioRoute.java](../mobile/android/app/src/main/java/com/mindgap/iris/AudioRoute.java)、[IrisService.java](../mobile/android/app/src/main/java/com/mindgap/iris/IrisService.java)。锁屏、耳机、后台留存从这些文件和对应的 JS 状态一起排查。
- **边缘条截图**从 [EdgeService.java](../mobile/android/app/src/main/java/com/mindgap/iris/EdgeService.java) 进入 [CaptureActivity.java](../mobile/android/app/src/main/java/com/mindgap/iris/CaptureActivity.java) 与 [ScreenCaptureService.java](../mobile/android/app/src/main/java/com/mindgap/iris/ScreenCaptureService.java)，由 [EdgeInbox.java](../mobile/android/app/src/main/java/com/mindgap/iris/EdgeInbox.java) 和 [edge-voice.js](../static/edge-voice.js) 交给页面。系统分享走 [ShareInbox.java](../mobile/android/app/src/main/java/com/mindgap/iris/ShareInbox.java)。
- **账号与部署**由 [ops/channels/router.py](../ops/channels/router.py) 根据认证 Cookie 选通道。first001 和 cheng 走 8002，mma 走 8003，其他账号走 stable 8001，认证路由用 8004。同一发布代码可以运行在三个通道，`ENGLISHGAP_PUBLIC_MAIN` 与各功能开关决定该发布中对谁启用。共用的是账户注册库和存储根，账内 SQLite 与附件按账号解析。[runtime.py](../ops/channels/runtime.py) 约束通道与后台扫描范围。
- **操作边界**按仓库 `AGENTS.md` 和本轮授权发布。主开发通道通常面向 first001 与 cheng，全量发布、推送、设备操作按当次要求。发布前核对线上实跑版本、通道、后台任务与回退路径。默认仅回退代码，保留最新用户数据。正式数据库和凭据留在服务器。

## 6. 接手后的第一个问题

用户反馈**语音或文字发出英文后，原句纠错显示慢**。截至本次交接处于已定位、待实现阶段。

| 已核对 | 直接看哪里 |
| --- | --- |
| 线上纠错复用 `LLM_MODEL=openai/qwen3.8-omni-flash`，已关闭思考。请求只带本条输入、纠错指令和最多 400 字符的上一条 AI 回答 | [correct.py](../app/correct.py) 的 `check`，[llm.py](../app/llm.py) 的 `_kwargs` 和 `complete` |
| 文字请求与回答并行启动。纠错结果只在 Omni 流吐出下一条事件时检查，回答结束后的迟到结果还会排在标签和拓展之后。本地模拟中结果先就绪，约 440 ms 后才发出，这是该路径的复现值 | [omni_output.py](../app/omni_output.py) 的 `message_events` |
| 语音要等转写和完整意图判断，再启动纠错。一次较早线上样本的纠错调用约 0.69 秒，最新通话样本未触发英文门槛，暂时没有该次主诉的完整分段计时 | [realtime_voice_intent.py](../app/realtime_voice_intent.py) 的 `judge_turn`，[realtime_voice.py](../app/realtime_voice.py) 的 `correction` 和 `trace` |

建议先让文字批注就绪即发，保留消息 ID、版本和删除检查，同时覆盖「回答已结束，标签仍在生成」「下一条消息已发出」两种情况。语音继续用完整意图准入，补脱敏分段计时，区分说完到转写、转写到纠错发起、模型返回及界面更新。记录耗时时用数值和轮次 ID，避免记录用户原句和凭据。

## 7. 本地验证

安装依赖与 Android 构建见 [README](../README.md)。根目录安装依赖后，可在 PowerShell 用独立数据目录启动 mock 服务。

```powershell
$env:DATA_DIR = Join-Path ([System.IO.Path]::GetTempPath()) ("saturn-codemap-" + [guid]::NewGuid())
$env:LLM_MODEL = "mock"
$env:VOICE_MODEL = "mock"
$env:VOICE_UNIFIED_OUTPUT = "off"
$env:VOICE_LEARNING_NOTES = "off"
$env:NIGHTLY_ORGANIZE = "off"
$env:ACCOUNTS_ENABLED = "0"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

| 改动范围 | 优先检查 |
| --- | --- |
| 文字流、原生 Omni、标签 | [tests/test_omni_output.py](../tests/test_omni_output.py)、[tests/test_learning_notes.py](../tests/test_learning_notes.py)、[scripts/ui_checks/unified_omni.py](../scripts/ui_checks/unified_omni.py) |
| 实时通话、打断、续说 | [tests/test_intent_bridge.py](../tests/test_intent_bridge.py)、[tests/test_voice_response_ownership.py](../tests/test_voice_response_ownership.py)、[tests/test_voice_interruption_gate.py](../tests/test_voice_interruption_gate.py)、[scripts/ui_checks/live_voice_resilience.py](../scripts/ui_checks/live_voice_resilience.py) |
| 卡片、复习、重写与垃圾箱 | [tests/test_gap_card.py](../tests/test_gap_card.py)、[tests/test_gap_review_regressions.py](../tests/test_gap_review_regressions.py)、[tests/test_message_rewrite.py](../tests/test_message_rewrite.py)、[tests/test_message_trash.py](../tests/test_message_trash.py) |
| 账号与通道 | [tests/test_channel_routing.py](../tests/test_channel_routing.py)、[tests/test_public_main_rollout.py](../tests/test_public_main_rollout.py)、[tests/accounts_check.py](../tests/accounts_check.py) |
| 截图和实体设备 | [scripts/ui_checks/README.md](../scripts/ui_checks/README.md) 里的装置与检查入口。使用 ADB 前先确认手机当前前台 App |

[scripts/check.py](../scripts/check.py) 提供统一离线入口，运行 `python scripts/check.py`，也可用 `--only pytest node syntax accounts cache` 选所需项。查语音真机问题时记录操作入口、网络、耳机与前后台状态，代码路径与实际播放链路要一起验收。
