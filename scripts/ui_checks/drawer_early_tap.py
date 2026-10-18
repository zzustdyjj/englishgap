"""功能栏还在滑出来时就点里面的一项：要立刻生效。"""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
B = os.environ.get("BASE", "http://127.0.0.1:8001")  # 本地服务器地址
OUT = Path(os.environ.get("OUT", REPO / "output"))  # 截图放这里
OUT.mkdir(exist_ok=True)
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

pw_ = dotenv_values(REPO / ".env").get("ACCESS_PASSWORD") or ""
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    pg.set_default_timeout(5000)
    J = pg.evaluate
    cdp = ctx.new_cdp_session(pg)
    pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter")
    pg.wait_for_timeout(3500)

    def tap(x, y):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        pg.wait_for_timeout(40)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    for wait in (120, 250):
        J("showPage('home')"); pg.wait_for_timeout(800)
        # 从左往右快速一划，松手后功能栏自己滑完
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 40, "y": 500}]})
        for i in range(1, 6):
            pg.wait_for_timeout(16)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": 40 + 30 * i, "y": 500}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(wait)
        pos = J("document.querySelector('#drawer').style.transform")
        box = pg.locator("#drawer button[data-page=gaps]").bounding_box()
        x = 40; hit = J(f"document.elementFromPoint({x},{box['y'] + box['height'] / 2})?.closest('[data-page]')?.dataset.page"); tap(x, box["y"] + box["height"] / 2)
        pg.wait_for_timeout(900)
        print(f"  抬手后 {wait}ms 点 GAP 库（功能栏在 {pos}，手指下是 {hit}）→ 当前页面：{J('currentPage')}")
    # 按返回拉出功能栏，还在滑的时候点“资料”
    J("showPage('gaps')"); pg.wait_for_timeout(800)
    J("window.irisBack()"); pg.wait_for_timeout(100)
    pos = J("document.querySelector('#drawer').style.transform")
    box = pg.locator("#drawer button[data-page=materials]").bounding_box()
    x = 40; hit = J(f"document.elementFromPoint({x},{box['y'] + box['height'] / 2})?.closest('[data-page]')?.dataset.page"); tap(x, box["y"] + box["height"] / 2); pg.wait_for_timeout(900)
    print(f"  返回键拉出功能栏 100ms 时点资料（功能栏在 {pos}，手指下是 {hit}）→ 当前页面：{J('currentPage')}")
    b.close()
