"""GAP 库往左划进图谱，其他学习页面进土星；设置页不行；返回回到原来的页面。"""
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

    def swipe_left(y=520):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 340, "y": y}]})
        for i in range(1, 11):
            pg.wait_for_timeout(16)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 340 - 28 * i, "y": y}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(1500)

    def state():
        return J("[currentPage, document.body.classList.contains('saturn-open') ? 'saturn' : gapMapOpen ? 'graph' : ''].filter(Boolean).join('+')")

    for page, expect in (("gaps", True), ("materials", True), ("history", True), ("settings", False)):
        J(f"showPage('{page}')"); pg.wait_for_timeout(800)
        swipe_left()
        got = state()
        ok = got == ("gaps+graph" if page == "gaps" else f"{page}+saturn" if expect else page)
        print(f"  {'✓' if ok else '✗'} {page} 往左划 → {got}")
        if not ok:
            fails.append(page)
        if expect:
            J("window.irisBack()"); pg.wait_for_timeout(1500)
            got = state()
            ok = got == page
            print(f"  {'✓' if ok else '✗'}   返回 → {got}")
            if not ok:
                fails.append(page + " back")
    print("errors:", errs[:3])
    b.close()
print("失败：", fails or "无")
