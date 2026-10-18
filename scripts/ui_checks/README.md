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
