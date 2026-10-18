# 界面交互的自动检查（点按、返回键、手势）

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
| `drawer_back_and_swipe.py` | 返回键一层层退：GAP 卡片 → GAP 库 → 拉出功能栏 → 回 Iris → 首页第一下只提示、第二下才退出；页面上左右划开合功能栏、划过列表不误点 |
| `drawer_history_gear_exit.py` | 功能栏：历史对话展开、点进某一天、齿轮进设置、首页连按两下退出、页面上跟手拖出功能栏 |
| `drawer_early_tap.py` | 功能栏还在滑的时候就点里面的一项，要立刻生效（划出来之后 120 / 250 ms、按返回拉出来 100 ms） |
| `saturn_from_pages.py` | 各页面往左划进土星（设置页不行），返回回到原来的页面 |
| `startup_and_drawer_list.py` | 启动时 JS 还没跑起来那一刻屏幕是首页的样子（不闪顶栏）；点功能栏里的对话会收起；列表有“收起” |
| `rapid_back_and_drawer_intent.py` | 卡片快速返回 / 首帧取消 / 退场重开、抽屉拖动与取消不误触、17 天历史分页重绘不误开对话；失败返回非零退出码 |
| `interruptible_transitions.py` | 栏内按钮/空白/历史条目左划收起、长历史上下滚动、0/20/50ms 连续点按、动画中返回与取消、卡片和土星退出时点按、列表按住刷新、历史/精听请求乱序与菜单取消；支持真机 CDP |
| `history_cascade.py` | 历史列表高度过渡、条目错落淡入、收起中反向展开、动画中点开、相同数据刷新不重播、减少动态效果 |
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

## 原生土星悬浮窗

`BubbleOverlayTest` 在手机上直接展示原生控件，检查品牌、状态文字、两个操作、结束确认和吸边中重新按住；不打开麦克风或发送学习消息。手机需已有悬浮窗权限。

在 `mobile/android` 内、使用 JDK 21：

```powershell
.\gradlew.bat :app:testDebugUnitTest
.\gradlew.bat :app:assembleDebugAndroidTest -I ../../scripts/ui_checks/android_overlay.gradle
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb shell am instrument -w com.saturn.english.test/androidx.test.runner.AndroidJUnitRunner
```

测试 APK 复用本机正式签名，目标 App 保持正式包；不要为签名冲突卸载主 App 或清数据。在 worktree 内可用 `SATURN_SIGNING_PROPERTIES` 指向主仓库的本机签名配置文件，不能把配置复制进提交。只构建 `:app:` 测试，第三方库的示例测试不在本项目范围内。

传入 `-e preview true` 可把展开的悬浮窗留在屏幕上约 20 秒供实拍。测试还会保存深浅底色快照到手机的 `Android/data/com.saturn.english/files/ui-checks/overlay-expanded*.png`。验收后可卸载仅用于测试的 `com.saturn.english.test`。
