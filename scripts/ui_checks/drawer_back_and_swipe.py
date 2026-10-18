"""功能栏的页面：返回 / 从左往右划 → 拉出功能栏；功能栏开着再返回 → 回 Iris；首页连按两下返回才退出。"""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
B = os.environ.get("BASE", "http://127.0.0.1:8001")  # 本地服务器地址
OUT = Path(os.environ.get("OUT", REPO / "output"))  # 截图放这里
OUT.mkdir(exist_ok=True)
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

pw_ = dotenv_values(REPO / ".env").get("ACCESS_PASSWORD") or ""
fails = []

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    pg.set_default_timeout(5000)
    errs = []
    pg.on("pageerror", lambda e: errs.append(e.stack))
    J = pg.evaluate
    cdp = ctx.new_cdp_session(pg)
    pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter")
    pg.wait_for_timeout(3500)

    def where():
        return J("""(() => { const b = document.body.classList, l = [currentPage];
          if (b.contains('drawer-open')) l.push('drawer');
          if (document.querySelector('#app-sheet').classList.contains('open')) l.push('sheet');
          if (currentPage === 'history' && !document.querySelector('#day-view').classList.contains('hidden')) l.push('day');
          return l.join('+'); })()""")

    def check(expect, label, got=None):
        got = got or where()
        ok = got == expect
        print(f"  {'✓' if ok else '✗'} {label} → {got}" + ("" if ok else f"（应该是 {expect}）"))
        if not ok:
            fails.append(label)

    def back(expect, label):
        r = J("window.irisBack()"); pg.wait_for_timeout(600)
        check(expect, label, None if r else "EXIT")

    def swipe(x0, x1, y=500):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y}]})
        for i in range(1, 9):
            pg.wait_for_timeout(16)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x0 + (x1 - x0) * i / 8, "y": y}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(600)

    def go(page):
        J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(400)
        pg.click(f"#drawer button[data-page={page}]"); pg.wait_for_timeout(900)

    def open_day(n):  # 功能栏 → 历史对话（展开）→ 第 n 天
        J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(600)
        if not J("document.querySelector('#nav-history').classList.contains('open')"):
            pg.click("#nav-history"); pg.wait_for_timeout(900)
        pg.locator(".dh-item").nth(n).click(); pg.wait_for_timeout(900)

    print("返回键")
    open_day(1); check("history+day", "从功能栏打开某一天的对话")
    back("history+drawer+day", "对话里按返回（拉出功能栏，对话还在后面）")
    back("home", "功能栏开着再按返回")
    go("gaps"); pg.locator(".gap-row").first.click(); pg.wait_for_timeout(600)
    check("gaps+sheet", "点开一条 GAP")
    back("gaps", "GAP 卡片开着按返回")
    back("gaps+drawer", "GAP 库上按返回")
    pg.click("#drawer .nav-gear"); pg.wait_for_timeout(800)
    back("settings+drawer", "从功能栏换到设置，再按返回")
    back("home", "再按返回")
    back("home", "首页第一下返回（只提示“再按一次退出”）")
    back("EXIT", "两秒内再按一下")

    print("手势")
    go("gaps")
    swipe(80, 330); check("gaps+drawer", "GAP 库上从左往右划")
    swipe(330, 60); check("gaps", "功能栏开着往左划")
    swipe(80, 330, 230); check("gaps+drawer", "在某一条上划（不该点开它）")
    print("    点开了那一条吗：", J("document.querySelector('#app-sheet').classList.contains('open')"))
    print("errors:", errs[:3])
    b.close()
print("失败：", fails or "无")
