"""功能栏改版：齿轮、历史对话展开、点进对话、返回、首页连按两下退出、页面上跟手拖出功能栏。"""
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
fails = []

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 400, "height": 860}, device_scale_factor=2, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    pg.set_default_timeout(5000)
    errs = []
    pg.on("pageerror", lambda e: errs.append(e.stack))
    J = pg.evaluate
    cdp = ctx.new_cdp_session(pg)
    pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter")
    pg.wait_for_timeout(3500)

    def where():
        return J("[currentPage, document.body.classList.contains('drawer-open') ? 'drawer' : ''].filter(Boolean).join('+')")

    def check(expect, label, got=None):
        got = got if got is not None else where()
        print(f"  {'✓' if got == expect else '✗'} {label} → {got}" + ("" if got == expect else f"（应该是 {expect}）"))
        if got != expect:
            fails.append(label)

    def back(expect, label):
        r = J("window.irisBack()"); pg.wait_for_timeout(700)
        check(expect, label, where() if r else "EXIT")

    J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(900)
    print("功能栏：", J("[...document.querySelectorAll('#drawer .nav-label')].map(e => e.textContent)"), "| 齿轮：",
          J("!!document.querySelector('.drawer-foot .nav-gear')"))
    pg.click("#nav-history"); pg.wait_for_timeout(1200)
    items = J("[...document.querySelectorAll('.dh-item')].map(e => e.innerText.replace(/\\n/g, ' | '))")
    print("历史对话：", items, "| 展开更多：", J("document.querySelector('.dh-more')?.innerText || null"))
    pg.screenshot(path=str(OUT / "dr1.png"))
    pg.locator(".dh-item").first.click(); pg.wait_for_timeout(1200)
    check("history", "点一条对话")
    print("    显示的是：", J("document.querySelector('#day-view b')?.textContent"))
    back("history+drawer", "对话里按返回")
    pg.click(".nav-gear"); pg.wait_for_timeout(900)
    check("settings", "点齿轮")
    back("settings+drawer", "设置里按返回")
    back("home", "功能栏开着再按返回")
    back("home", "首页第一下返回（只提示）")
    print("    提示：", J("document.querySelector('#toast')?.textContent"))
    back("EXIT", "两秒内再按一下")

    # 页面上跟手拖：拖到一半看功能栏的位置，再松手
    J("showPage('gaps')"); pg.wait_for_timeout(800)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 40, "y": 500}]})
    for i in range(1, 7):
        pg.wait_for_timeout(16)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 40 + 20 * i, "y": 500}]})
    print("  拖到一半时功能栏：", J("document.querySelector('#drawer').style.transform"))
    for i in range(7, 14):
        pg.wait_for_timeout(16)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 40 + 20 * i, "y": 500}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []}); pg.wait_for_timeout(1200)
    check("gaps+drawer", "GAP 库上跟手拖出功能栏")
    print("errors:", errs[:3])
    b.close()
print("失败：", fails or "无")
