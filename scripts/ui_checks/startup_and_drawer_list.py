"""启动不闪顶栏；功能栏里点对话会收起；历史对话有“收起”；设置上面没有线。"""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
B = os.environ.get("BASE", "http://127.0.0.1:8001")  # 本地服务器地址
OUT = Path(os.environ.get("OUT", REPO / "output"))  # 截图放这里
OUT.mkdir(exist_ok=True)
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

pw_ = dotenv_values(REPO / ".env").get("ACCESS_PASSWORD") or ""
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 400, "height": 860}, device_scale_factor=2)
    pg = ctx.new_page()
    pg.set_default_timeout(8000)
    J = pg.evaluate
    pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter")
    pg.wait_for_timeout(3000)
    # 启动：JS 还没跑起来那一刻屏幕上是什么（关掉 JS 打开首页，用同一个登录）
    nojs = b.new_context(viewport={"width": 400, "height": 860}, device_scale_factor=2, java_script_enabled=False,
                         storage_state=ctx.storage_state())
    p2 = nojs.new_page()
    p2.goto(B + "/")
    print("启动中（JS 还没跑）：", p2.evaluate("1") if False else "", end="")
    p2.screenshot(path=str(OUT / "boot_mid.png"))
    nojs.close()
    pg.goto(B + "/"); pg.wait_for_timeout(3000)
    # 功能栏
    J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(700)
    if not J("document.querySelector('#nav-history').classList.contains('open')"):
        pg.click("#nav-history"); pg.wait_for_timeout(1000)
    print("设置上面的线：", J("getComputedStyle(document.querySelector('.drawer-foot')).borderTopWidth"))
    print("列表最后：", J("document.querySelector('.dh-actions')?.innerText"))
    pg.locator(".dh-item").nth(1).click(); pg.wait_for_timeout(900)
    print("点第一天 → 功能栏开着吗：", J("document.body.classList.contains('drawer-open')"), J("document.querySelector('#day-view b')?.textContent"))
    J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(700)
    pg.locator(".dh-item").nth(2).click(); pg.wait_for_timeout(900)
    print("在看某一天时点另一天 → 功能栏开着吗：", J("document.body.classList.contains('drawer-open')"), J("document.querySelector('#day-view b')?.textContent"))
    J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(700)
    pg.click(".dh-actions button:last-child"); pg.wait_for_timeout(500)
    print("点“收起” → 列表还展开吗：", J("!document.querySelector('#drawer-history').hidden"))
    b.close()
