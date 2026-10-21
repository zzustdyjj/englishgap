"""设置页（分组列表、子页、保存、右划返回）和导航弹簧动画（落定、按住停、甩动）。深浅两套主题各跑一遍。"""
import os
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
B = os.environ.get("BASE", "http://127.0.0.1:8001")  # 本地服务器地址
OUT = Path(os.environ.get("OUT", REPO / "output"))  # 截图放这里
OUT.mkdir(exist_ok=True)
pw_ = dotenv_values(REPO / ".env").get("ACCESS_PASSWORD") or ""
fails = []
def check(name, ok, got=""):
    print(f"  {'✓' if ok else '✗'} {name} {got}")
    if not ok: fails.append(name)

with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    for theme in ("dark", "light"):
        ctx = b.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True, device_scale_factor=2,
                            color_scheme=theme)
        pg = ctx.new_page()
        pg.set_default_timeout(6000)
        errs = []
        pg.on("pageerror", lambda e: errs.append(e.stack))
        pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
        J = pg.evaluate
        cdp = ctx.new_cdp_session(pg)
        pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter")
        pg.wait_for_timeout(3000)
        print("theme", theme)

        def swipe(x0, x1, y=500, steps=8, dt=16):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": y}]})
            for i in range(1, steps + 1):
                pg.wait_for_timeout(dt)
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x0 + (x1 - x0) * i / steps, "y": y}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

        if theme == "dark":
            # 弹簧：拉开功能栏多久落定、落定后位置对不对
            J("window.__t0 = performance.now(); document.body.classList.add('drawer-open')")
            pg.wait_for_function("!nav.spring", timeout=3000)
            dur = J("performance.now() - window.__t0")
            check("功能栏打开动画落定", 250 < dur < 700, f"{dur:.0f}ms")
            check("落定后功能栏在位", J("document.querySelector('#drawer').style.transform") == "translate3d(0px, 0px, 0px)",
                  J("document.querySelector('#drawer').style.transform"))
            check("动画撤掉了", J("document.querySelector('#drawer').getAnimations().length") == 0)
            # 中途按住：停在手指下
            J("document.body.classList.remove('drawer-open')"); pg.wait_for_timeout(120)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 200, "y": 500}]})
            pg.wait_for_timeout(200)
            x1 = J("nav.x"); pg.wait_for_timeout(150); x2 = J("nav.x")
            check("动画中按下就停住", x1 == x2 and 0 < x1 < 280, f"{x1:.1f} → {x2:.1f}")
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
            pg.wait_for_function("!nav.spring", timeout=3000)
            check("松手后接着走完回首页", J("nav.x") == 0)
            # 手指甩出功能栏、甩进土星、再回来
            swipe(40, 260); pg.wait_for_timeout(900)
            check("右划拉出功能栏", J("document.body.classList.contains('drawer-open') && nav.x === drawerW()"))
            swipe(260, 40); pg.wait_for_timeout(900)
            check("左划收起", J("!document.body.classList.contains('drawer-open') && nav.x === 0"))
            swipe(340, 60); pg.wait_for_timeout(1200)
            check("左划进土星", J("document.body.classList.contains('saturn-open') && nav.x === -innerWidth"))
            check("土星已预先装好", J("!!document.querySelector('#saturn-layer iframe')"))
            J("window.irisBack()"); pg.wait_for_timeout(1200)
            check("返回回首页", J("!document.body.classList.contains('saturn-open') && nav.x === 0"))

        # 设置
        J("showPage('settings')"); pg.wait_for_timeout(1200)
        pg.screenshot(path=str(OUT / f"set_list_{theme}.png"))
        rows = J("[...document.querySelectorAll('#settings .set-row .set-label')].map(e => e.textContent)")
        print("   rows:", rows)
        check("没有 null/false 文字", "null" not in J("document.querySelector('#settings').innerText") and "false" not in J("document.querySelector('#settings').innerText"))
        check("设置里不再有主题一行", "主题" not in rows)
        # 主题：功能栏左下角的太阳 / 月亮
        pg.click("#menu-btn"); pg.wait_for_timeout(700)
        check("功能栏打开", J("document.body.classList.contains('drawer-open')"))
        was = J("document.documentElement.dataset.theme")
        pg.click("#theme-toggle"); pg.wait_for_timeout(700)
        pg.screenshot(path=str(OUT / f"drawer_theme_{theme}.png"))
        now = J("document.documentElement.dataset.theme")
        check("太阳/月亮切换主题", now != was and now in ("light", "dark") and J("localStorage.getItem('theme')") == now)
        check("图标跟着主题", J("document.querySelector('#theme-toggle').classList.contains('is-light')") == (now == "light"))
        pg.click("#theme-toggle"); pg.wait_for_timeout(700)
        check("再点换回来", J("document.documentElement.dataset.theme") == was)
        J("showPage('settings')"); pg.wait_for_timeout(800)
        # 字幕开关
        sw = pg.locator(".set-row[role=switch]").first
        before = sw.get_attribute("aria-checked"); sw.click(); pg.wait_for_timeout(200)
        check("字幕开关切换", sw.get_attribute("aria-checked") != before and J("String(state.captions)") == sw.get_attribute("aria-checked"))
        sw.click()
        # 人设子页
        pg.get_by_text("人设与教学原则", exact=True).click(); pg.wait_for_timeout(600)
        check("子页标题", J("document.querySelector('#top-title').textContent") == "人设与教学原则")
        check("左上角是返回", J("document.querySelector('#menu-btn').textContent") == "‹")
        check("没改时没有保存", J("!document.querySelector('.top-save')"))
        pg.locator("#settings textarea").fill("测试人设 " + theme)
        check("改了出现保存", J("!!document.querySelector('.top-save')"))
        pg.screenshot(path=str(OUT / f"set_agent_{theme}.png"))
        J("window.irisBack()"); pg.wait_for_timeout(400)
        check("没保存就返回会问", J("!!document.querySelector('.dialog-overlay')"))
        pg.locator(".dialog-overlay button", has_text="继续编辑").click(); pg.wait_for_timeout(300)
        check("继续编辑还在子页", J("setUI.view") == "agent")
        pg.click(".top-save"); pg.wait_for_timeout(600)
        check("保存后按钮消失", J("!document.querySelector('.top-save')"))
        check("服务器上已保存", J("fetch('/api/memory').then(r=>r.json()).then(m=>m.agent)") == "测试人设 " + theme)
        # 右划回列表
        swipe(30, 330, y=600, steps=10)
        pg.wait_for_timeout(700)
        check("子页右划回列表", J("setUI.view") is None and J("document.querySelector('#menu-btn').textContent") == "☰")
        check("右划没拉出功能栏", J("!document.body.classList.contains('drawer-open')"))
        # 关于我 + 历史版本
        pg.get_by_text("关于我", exact=True).click(); pg.wait_for_timeout(600)
        pg.screenshot(path=str(OUT / f"set_profile_{theme}.png"))
        pg.get_by_text("历史版本", exact=True).click(); pg.wait_for_timeout(800)
        pg.screenshot(path=str(OUT / f"set_versions_{theme}.png"))
        J("window.irisBack()"); pg.wait_for_timeout(500)
        check("返回先关历史版本", J("setUI.view") == "profile")
        pg.click("#menu-btn"); pg.wait_for_timeout(500)
        check("左上角返回回列表", J("setUI.view") is None)
        # 账号
        acc = pg.locator(".set-account .set-row")
        if acc.count():
            acc.click(); pg.wait_for_timeout(600)
            pg.screenshot(path=str(OUT / f"set_account_{theme}.png"))
            J("window.irisBack()"); pg.wait_for_timeout(500)
        # 设置列表再返回：拉出功能栏
        J("window.irisBack()"); pg.wait_for_timeout(600)
        check("设置页返回拉出功能栏", J("document.body.classList.contains('drawer-open')"))
        # 恢复默认人设
        J("fetch('/api/memory').then(r=>r.json()).then(m=>fetch('/api/memory/agent',{method:'PUT',headers:{'Content-Type':'application/json','X-Saturn-Request':'1'},body:JSON.stringify({content:m.agent_default})}))")
        print("   errors:", errs[:3])
        if errs: fails.append(theme + " errors")
        ctx.close()
    b.close()
print("失败：", fails or "无")
raise SystemExit(1 if fails else 0)
