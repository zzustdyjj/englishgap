# 界面交互的自动检查（点按、返回键、手势）

账户流程：`accounts_flow.py` 在本地 mock 服务上验证自行注册、密码确认、恢复码、退出与重置。
该服务设置 `ACCOUNTS_ENABLED=1`，默认端口 8795。后端隔离另运行 `python tests/accounts_check.py`，
它自建临时数据库并包含原数据保留与后台隔离检查；客户端进度隔离运行 `node tests/accounts_client.cjs`。
下面的旧交互脚本仍使用独立临时数据目录和旧访问密码模式（不设置 ACCOUNTS_ENABLED），用于检查导航本身。

用 Playwright 在 Edge 里模拟手机（触屏、400×860），一步步按返回、划、点，打印每一步之后停在哪个界面。
不是 pytest 测试（要起服务器、要真模型的部分不稳定），改了交互之后手动跑一遍。

## 准备

```bash
# 1. 用一个临时数据目录，不碰本地的真实数据库
set DATA_DIR=E:/Project/handoff-demo-data        # PowerShell: $env:DATA_DIR="E:/Project/handoff-demo-data"
python scripts/ui_checks/seed_demo_days.py        # 造 3 天的对话、57 条 GAP（只在空库里造一次）
# 2. 用同一个 DATA_DIR 起服务器
python -m uvicorn app.main:app --port 8001
```

脚本默认连 `http://127.0.0.1:8001`（环境变量 `BASE` 可改），密码从仓库根目录的 `.env` 读，截图放 `output/`（环境变量 `OUT` 可改）。

## 脚本

| 脚本 | 查什么 |
|---|---|
| `message_tap_actions.py` | 本地 mock 8798：轻点消息图标、系统文字选择不被拦截、复制反馈/朗读停止、原位编辑、更多删除、滚动收起、不跳布局及深浅主题。`message_menu_trash.py` 默认转到此检查；旧长按行为仅保留历史基线参考 |
| `chat_rewrite_bounce.py` | 本地 mock 8798：原位重写、保留后续轮次、失败保留修改稿，以及上下边界触摸回弹与减少动画；后端学习证据/灰度分别见 `test_message_rewrite.py`、`accounts_rewrite_check.py` |
| `chat_reading.py` | 本地 mock 8798：新回复不抢历史滚动、流式增长与手动滚动同帧竞争、迟到图片/键盘高度保持阅读位置、点击新回复返回底部、文字页返回先收输入焦点、长消息菜单靠近手指及滚动取消长按 |
| `message_menu_trash.py` | 仅本地无密码 mock（默认 8798）：深浅主题消息旁菜单、按住不缩放、单条移入/恢复原位、图片和纯播放指令、返回关闭及窄屏边界；`--baseline` 检查旧底部菜单。后端七天期限、账户隔离和迁移见 `tests/test_message_trash.py` |
| `drawer_back_and_swipe.py` | 返回键一层层退：GAP 卡片 → GAP 库 → 拉出功能栏 → 回 Iris → 首页第一下只提示、第二下才退出；页面上左右划开合功能栏、划过列表不误点 |
| `drawer_history_gear_exit.py` | 功能栏：历史对话展开、点进某一天、齿轮进设置、首页连按两下退出、页面上跟手拖出功能栏 |
| `drawer_early_tap.py` | 功能栏还在滑的时候就点里面的一项，要立刻生效（划出来之后 120 / 250 ms、按返回拉出来 100 ms） |
| `saturn_from_pages.py` | 各页面往左划进土星（设置页不行），返回回到原来的页面 |
| `startup_and_drawer_list.py` | 启动时 JS 还没跑起来那一刻屏幕是首页的样子（不闪顶栏）；点功能栏里的对话会收起；列表有“收起” |
| `rapid_back_and_drawer_intent.py` | 卡片快速返回 / 首帧取消 / 退场重开、抽屉拖动与取消不误触、17 天历史分页重绘不误开对话；失败返回非零退出码 |
| `interruptible_transitions.py` | 栏内按钮/空白/历史条目左划收起、长历史上下滚动、0/20/50ms 连续点按、动画中返回与取消、卡片和土星退出时点按、列表按住刷新、历史/精听请求乱序与菜单取消；支持真机 CDP |
| `voice_completion.py` | 仅本地无密码 mock（默认 8796）：听力题只有指令、没有文字时结束等待，显示提示与原声重播；检查语音提问、主动出题、历史重绘及迟到的结束事件；不开麦、不调用模型 |
| `live_voice_resilience.py` | 同一 8796 mock：实时轮次取消后的迟到转写、有限接话等待状态、单句错误保留通话、重连保留静音、重复播放回调及 PCM/文件音频互斥；不开麦、不调用模型 |
| `history_cascade.py` | 历史列表高度过渡、条目错落淡入、收起中反向展开、动画中点开、相同数据刷新不重播、减少动态效果 |
| `settings_and_spring.py` | 设置的分组列表、功能栏左下角太阳/月亮切换深浅主题、Iris 样子底部选择、开关、子页（改了才出现保存、没保存返回会问、右划回列表、历史版本）；导航弹簧动画落定时间、动画中按住停住、甩动拉出/收起功能栏、进出土星 |
| `polish_round.py` | 历史某天顶栏是日期、新建资料是单独一层（填了返回会问）、GAP 加载占位/行右边只写类别/卡片一个主要动作/⋯ 菜单/已忽略与取消忽略、长按气泡菜单（轻点不出、长按不拉功能栏）、没回上来时气泡里重试、新账号首页自我介绍；另需 `ACCOUNT_BASE`（ACCOUNTS_ENABLED=1、LLM_MODEL=mock 的本地服务，默认 8795） |
| `saturn_views.py` | 土星的两种看法：小眼睛菜单、全景 ↔ 近景切换、近景里图例只亮那一道环、拖动转环、日历、返回先关菜单、记住上次的看法 |
| `saturn_theme.py` | 截图取样检查浅色全景→近景没有变成深色底；即时切换深浅主题、跟随系统、中途反向切换，以及 JS/WebGL 错误 |
| `phone_probe.py` | **真机**：接上手机的 WebView 调试端口，记录一次右划过程中的 pointer 事件（看手势被谁收走） |
| `phone_swipe.py` | **真机**：用 `adb shell input swipe` 在手机上真实地划，截图看结果 |

输出里 `✓` 是对、`✗` 是不对（后面写着应该是什么），最后一行是失败的项。

## 真机调试（安卓）

```bash
adb devices
adb shell pidof com.saturn.english                        # 得到 PID
adb forward tcp:9333 localabstract:webview_devtools_remote_<PID>
python scripts/ui_checks/phone_probe.py 150 800 800       # 从 (150,800) 划到 (800,800)，坐标是手机物理像素
```

Playwright 用 `chromium.connect_over_cdp("http://127.0.0.1:9333")` 能直接操作手机里的页面（刷新、执行 JS、读状态）。
Git Bash 里调 adb 要加 `MSYS_NO_PATHCONV=1`，不然 `/sdcard` 之类的路径会被改写。

## 快速操作与长历史回归

先运行上面的五个浏览器检查，再运行新增的边界检查（使用同一个临时测试服务器）：

```powershell
$env:BASE="http://127.0.0.1:8001"
python scripts/ui_checks/rapid_back_and_drawer_intent.py
$env:UI_THEME="light"
python scripts/ui_checks/rapid_back_and_drawer_intent.py
Remove-Item Env:UI_THEME
```

新增检查会在浏览器内拦截历史列表接口，提供 17 天的数据，不改数据库。普通点按与分页用触屏 tap；拖动后回起点、取消后抬起用 PointerEvent 生命周期复现，另用宽屏真实鼠标拖动验证浏览器补发的 click。其他脚本的 CDP 触摸滑动仍需一并运行。

在隔离 worktree 内运行时，如那里没有 `.env`，可设置 `UI_ENV_FILE` 指向主仓库 `.env`，仅用于读取本地测试登录密码；也可设置 `ACCESS_PASSWORD`。不要把 `.env` 复制进提交。

## 可打断的连续操作

```powershell
$env:BASE="http://127.0.0.1:8001"
python scripts/ui_checks/interruptible_transitions.py
# 同一套操作在手机 WebView 上执行（已配置 adb forward，且测试 APK 开启 WebView 调试）
$env:CDP_URL="http://127.0.0.1:9333"
python scripts/ui_checks/interruptible_transitions.py
Remove-Item Env:CDP_URL
```

真机模式只查看页面和操作界面，不发送学习消息；慢请求用内存里的模拟 api 复现，不改真实资料。正式 APK 默认不开 WebView 调试，测试后应恢复正式签名版。`UI_ASSETS_ROOT` 可指向隔离 worktree，在手机会话里临时拦截网页和静态文件来预览候选代码，结束后取消拦截并刷新；它不部署服务器。

交互原则参考 Apple [Designing Fluid Interfaces](https://developer.apple.com/videos/play/wwdc2018/803/)：新输入接管当前画面，不等待旧动画结束。`static/interaction.js` 按物理手势识别点按和尾随 click；导航从当前位移改向；卡片只有可见部分接收输入，退出遮罩不阻挡下一次操作；异步选择只接受最新请求。

历史列表动效单独运行 `python scripts/ui_checks/history_cascade.py`。它使用 Web Animations 的时间取样检查真实渲染出的高度和透明度，另用 CDP 触摸验证展开中点按；系统要求减少动态效果时，列表直接展开或收起。截图为 `history-opening.png`。

## 原生边缘条和后台语音

`python scripts/ui_checks/voice_playback.py` 在本地 mock 页面检查实际 PCM → GAP 原声 → PCM 排队，以及重播结束恢复收听、保留主动静音。旧 Android 独立音频焦点回调已由后续实现替代，此脚本不再伪造 `handleAudioFocus`；真实耳机/锁屏路由仍需真机验收。

`node tests/voice_bargein.cjs` 用实际收音状态机验证插话短句保留、等待期间接话、不同 PCM 分帧大小、后台集中回调以及杂音/静音过滤；不开麦。`voice_completion.py` 还检查插话后旧回复的迟到文字和收尾不会覆盖新一轮；可用 `UI_APP_JS` 指向候选 JS 文件对比修复前后。

`BubbleOverlayTest` 在手机上直接展示原生控件，检查窄长条、内滑菜单、上下移动、取消不误点、结束后保留待命入口；另用系统派发的真实指针事件验证边缘滑动不被系统返回手势抢走，展开时手柄不跳位。不打开麦克风或发送学习消息，手机需已有悬浮层权限。

在 `mobile/android` 内、使用 JDK 21：

```powershell
.\gradlew.bat :app:testDebugUnitTest
.\gradlew.bat :app:assembleDebugAndroidTest -I ../../scripts/ui_checks/android_overlay.gradle
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell am instrument -w com.saturn.english.test/androidx.test.runner.AndroidJUnitRunner
```

测试 APK 复用本机正式签名，目标 App 保持正式包；不要为签名冲突卸载主 App 或清数据。在 worktree 内可用 `SATURN_SIGNING_PROPERTIES` 指向主仓库的本机签名配置文件，不能把配置复制进提交。只构建 `:app:` 测试，第三方库的示例测试不在本项目范围内。

验收后卸载仅用于测试的 `com.saturn.english.test`。

`node tests/edge_voice.cjs` 检查原生 PCM 解码、迟到的开麦取消、先挂图再开麦、慢会话加载期间取消时撤销截图且不重新开麦。

`VoiceLifetimeTest` 在正式签名包内实际启动原生麦克风（不上传音频），刷新网页后确认原生录音和麦克风前台服务都停止，边缘条待命服务保留。主文档跳转、登录页和页面销毁时都必须释放录音，不能只依赖 JS 调用结束。

`edge_assistant_phone.py` 是 OPPO PKT110（480dpi、fontScale .9）的完整原生流程检查：待命 → 准备中返回 / 取消截图授权 → 截图后自动开麦 → 原生菜单结束 → 旧截图失败不打断新通话 → Home 后持续收音。需要指向本地无密码 mock 服务器的临时调试 APK、ADB reverse 及 WebView 调试；脚本拒绝生产网址和非 mock 模型。会操作系统截图授权、临时打开麦克风，原图保存在 OUT，不把画面提交到生产服务。不能对正式数据运行这个测试。

正式包验收：打开一次 App，回桌面后内滑边缘条；截图授权点取消应保持待命，点开始应看到原软件画面挂好并自动收音；App 内开始通话再按 Home 也应继续。结束后条仍在、麦克风服务已停止、屏幕捕获服务已关闭。耳机路由和短视频音频抢占需进一步实际体验。正式包必须恢复服务器 URL、关闭 WebView 调试，并使用 `adb install -r` 覆盖保留数据。
