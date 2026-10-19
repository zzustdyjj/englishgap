"""土星的两种看法：小眼睛菜单、全景 ↔ 近景（镜头飞过去）、近景里图例筛选只亮那一道环、拖动转环不退出、日历、
返回先关菜单、记住上次的看法。深浅主题各截一套图放 OUT。"""
import os
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
B = os.environ.get("BASE", "http://127.0.0.1:8001")
OUT = Path(os.environ.get("OUT", REPO / "output"))
OUT.mkdir(exist_ok=True)
pw_ = dotenv_values(REPO / ".env").get("ACCESS_PASSWORD") or ""
fails = []


def check(n, ok, g=""):
    print(f"  {'✓' if ok else '✗'} {n} {g}")
    if not ok:
        fails.append(n)


with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    for theme in ("dark", "light"):
        print("theme", theme)
        ctx = b.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True, device_scale_factor=2)
        # 每个浏览器会话第一次打开时清掉“上次的看法”，之后的刷新保留（用来查“记住上次”）
        ctx.add_init_script(f"try{{localStorage.setItem('theme','{theme}');"
                            "if(!sessionStorage.getItem('fresh')){sessionStorage.setItem('fresh','1');localStorage.removeItem('saturnView')}}catch(e){}")
        pg = ctx.new_page(); J = pg.evaluate
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        shot = lambda name: pg.screenshot(path=str(OUT / f"saturn_{name}_{theme}.png"))
        pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter"); pg.wait_for_timeout(3000)
        J("openSaturn()"); pg.wait_for_timeout(2000)
        fr = pg.frames[-1]
        check("默认全景", fr.evaluate("document.body.dataset.view") == "full")
        fr.click("#ui-toggle"); pg.wait_for_timeout(400)
        check("菜单写着近景", fr.evaluate("document.querySelector('#vm-view b').textContent") == "近景")
        shot("menu")
        fr.click("#vm-view"); pg.wait_for_timeout(700)
        shot("flying")
        pg.wait_for_timeout(1600)
        check("切到近景", fr.evaluate("document.body.dataset.view") == "near")
        shot("near")
        fr.locator("#legend button", has_text="表达").click(); pg.wait_for_timeout(900)
        shot("near_filter")
        fr.locator("#legend button", has_text="表达").click(); pg.wait_for_timeout(300)
        pg.mouse.move(300, 500); pg.mouse.down(); pg.mouse.move(360, 470, steps=8); pg.mouse.up(); pg.wait_for_timeout(800)
        check("近景拖动转环，没退出土星", J("document.body.classList.contains('saturn-open')"))
        fr.click("#cal-btn"); pg.wait_for_timeout(900)
        shot("near_cal")
        fr.click("#cal-close"); pg.wait_for_timeout(500)
        fr.click("#ui-toggle"); pg.wait_for_timeout(300)
        J("window.irisBack()"); pg.wait_for_timeout(300)
        check("返回先关菜单", not fr.evaluate("document.querySelector('#view-menu').classList.contains('open')")
              and J("document.body.classList.contains('saturn-open')"))
        fr.click("#ui-toggle"); pg.wait_for_timeout(300)
        check("菜单写着全景", fr.evaluate("document.querySelector('#vm-view b').textContent") == "全景")
        fr.click("#vm-view"); pg.wait_for_timeout(2200)
        check("回到全景", fr.evaluate("document.body.dataset.view") == "full")
        fr.click("#ui-toggle"); pg.wait_for_timeout(300); fr.click("#vm-view"); pg.wait_for_timeout(2000)
        pg.reload(); pg.wait_for_timeout(3500); J("openSaturn()"); pg.wait_for_timeout(3000)
        check("记住上次的看法", pg.frames[-1].evaluate("document.body.dataset.view") == "near")
        print("   errors:", errs[:3])
        if errs:
            fails.append(theme + " errors")
        ctx.close()
    b.close()
print("失败：", fails or "无")
raise SystemExit(1 if fails else 0)
