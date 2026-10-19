"""这一轮 UI 打磨：页面里的下一层（资料新建、历史某天）、GAP 卡片和“已忽略”、长按气泡、没回上来时气泡里重试、
加载占位；以及新账号第一次进来 Iris 的自我介绍。深浅主题各截一套图放 OUT。

BASE 指旧访问密码模式的本地服务（带演示数据），ACCOUNT_BASE 指 ACCOUNTS_ENABLED=1、LLM_MODEL=mock 的本地服务。"""
import os
import uuid
from pathlib import Path

from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
B = os.environ.get("BASE", "http://127.0.0.1:8001")
AB = os.environ.get("ACCOUNT_BASE", "http://127.0.0.1:8795")
OUT = Path(os.environ.get("OUT", REPO / "output"))
OUT.mkdir(exist_ok=True)
pw_ = dotenv_values(REPO / ".env").get("ACCESS_PASSWORD") or ""
fails = []


def check(name, ok, got=""):
    print(f"  {'✓' if ok else '✗'} {name} {got}")
    if not ok:
        fails.append(name)


with sync_playwright() as pw:
    b = pw.chromium.launch(channel="msedge")
    for theme in ("dark", "light"):
        print("theme", theme)
        ctx = b.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True, device_scale_factor=2)
        ctx.add_init_script(f"try{{localStorage.setItem('theme','{theme}')}}catch(e){{}}")
        pg = ctx.new_page()
        pg.set_default_timeout(6000)
        errs = []
        pg.on("pageerror", lambda e: errs.append(e.stack))
        J = pg.evaluate
        cdp = ctx.new_cdp_session(pg)
        shot = lambda name: pg.screenshot(path=str(OUT / f"{name}_{theme}.png"))
        pg.goto(B + "/login"); pg.fill("input[type=password]", pw_); pg.keyboard.press("Enter")
        pg.wait_for_timeout(3000)
        shot("home")

        # 历史里的某一天：顶栏是日期，没有页面里的“返回”，返回拉出功能栏
        J("document.body.classList.add('drawer-open')"); pg.wait_for_timeout(800)
        if not J("document.querySelector('#nav-history').classList.contains('open')"):
            pg.click("#nav-history"); pg.wait_for_timeout(900)
        pg.locator(".dh-item").nth(1).click(); pg.wait_for_timeout(1500)
        title = J("document.querySelector('#top-title').textContent")
        check("历史某天：顶栏是日期", title not in ("历史", "Iris") and "-" in title, title)
        check("历史某天：没有页面里的返回", "‹ 返回" not in J("document.querySelector('#page-history').innerText"))
        shot("day")
        J("window.irisBack()"); pg.wait_for_timeout(700)
        check("历史某天：返回拉出功能栏", J("document.body.classList.contains('drawer-open')"))
        J("document.body.classList.remove('drawer-open')"); pg.wait_for_timeout(500)

        # 资料：新建是单独一层
        J("showPage('materials')"); pg.wait_for_timeout(1000)
        check("资料页标题", J("document.querySelector('#top-title').textContent") == "资料")
        pg.click("#mat-new-btn"); pg.wait_for_timeout(700)
        check("新建资料：顶栏标题和返回", J("document.querySelector('#top-title').textContent") == "新建资料"
              and J("document.querySelector('#menu-btn').textContent") == "‹")
        check("新建资料：列表藏起来", J("document.querySelector('#mat-list-view').classList.contains('hidden')"))
        shot("mat_new")
        pg.locator("#mat-form input").first.fill("test")
        J("window.irisBack()"); pg.wait_for_timeout(400)
        check("填了内容返回会问", J("!!document.querySelector('.dialog-overlay')"))
        pg.locator(".dialog-overlay button", has_text="放弃").click(); pg.wait_for_timeout(600)
        check("放弃后回到列表", J("!document.querySelector('#mat-list-view').classList.contains('hidden')")
              and J("document.querySelector('#menu-btn').textContent") == "☰")

        # GAP 库：加载占位、行右边只写类别、卡片一个主要动作、⋯ 菜单、忽略 → 已忽略 → 取消忽略
        pg.route("**/api/gaps", lambda r: (pg.wait_for_timeout(700), r.continue_()))
        J("document.querySelector('#gap-list').replaceChildren()")
        J("showPage('gaps')"); pg.wait_for_timeout(350)
        check("GAP 库加载时有占位", J("document.querySelectorAll('#gap-list .skel').length") > 0)
        pg.wait_for_timeout(1200)
        pg.unroute("**/api/gaps")
        cats = J("[...document.querySelectorAll('.gap-cat')].map(e=>e.textContent)")
        check("行右边只写类别", "已解决" not in cats, str(sorted(set(cats))))
        shot("gaps")
        pg.locator(".gap-row").first.click(); pg.wait_for_timeout(800)
        check("卡片底部一个主要动作", J("document.querySelectorAll('#app-sheet .sheet-actions button').length") == 1)
        pg.click("#app-sheet .more-btn"); pg.wait_for_timeout(400)
        menu = J("[...document.querySelectorAll('#app-sheet .unit-tools .set-label')].map(e=>e.textContent)")
        check("⋯ 菜单", menu[:2] == ["改名", "编辑卡片"] and "忽略" in menu and "删除" in menu, str(menu))
        shot("gap_menu")
        word = J("document.querySelector('#app-sheet .sheet-head h3').firstChild.textContent")
        pg.locator("#app-sheet .set-row", has_text="忽略").first.click(); pg.wait_for_timeout(1200)
        pills = J("[...document.querySelectorAll('.cat-pill')].map(e=>e.textContent)")
        check("忽略后出现“已忽略”", any(p.startswith("已忽略") for p in pills), str(pills[-1:]))
        J("closeSheet()"); pg.wait_for_timeout(400)
        pg.locator(".cat-pill", has_text="已忽略").click(); pg.wait_for_timeout(500)
        words = J("[...document.querySelectorAll('.gap-word')].map(e=>e.textContent)")
        check("“已忽略”里能看到它", word in words, str(words))
        pg.locator(".gap-row").first.click(); pg.wait_for_timeout(700)
        shot("gap_ignored")
        pg.locator("#app-sheet .notice button", has_text="取消忽略").click(); pg.wait_for_timeout(1200)
        J("closeSheet()"); pg.wait_for_timeout(300)
        pills = J("[...document.querySelectorAll('.cat-pill')].map(e=>e.textContent)")
        check("取消忽略后“已忽略”消失、回到全部", not any(p.startswith("已忽略") for p in pills) and J("gapState.category") == "")

        # 首页：长按 Iris 的气泡
        J("showPage('home')"); pg.wait_for_timeout(800)
        J("""renderStream([{role:'user',text:'How do I say 我最近很忙?'},
             {role:'assistant',text:"You can say **I've been swamped lately.** It sounds natural in daily talk."}])""")
        pg.wait_for_timeout(600)
        box = pg.locator(".vs-reply").last.bounding_box()
        x, y = box["x"] + 30, box["y"] + 14
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        pg.wait_for_timeout(650)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(600)
        rows = J("[...document.querySelectorAll('#app-sheet.open .set-label')].map(e=>e.textContent)")
        check("长按 Iris 的话出菜单", rows == ["复制", "再听一遍", "这句没懂", "记下来"], str(rows))
        check("长按没拉出功能栏", J("!document.body.classList.contains('drawer-open') && nav.x === 0"))
        shot("bubble_menu")
        J("closeSheet()"); pg.wait_for_timeout(400)
        box = pg.locator(".vs-line.you").last.bounding_box()
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": box["x"] + 10, "y": box["y"] + 10}]})
        pg.wait_for_timeout(650)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(600)
        rows = J("[...document.querySelectorAll('#app-sheet.open .set-label')].map(e=>e.textContent)")
        check("长按自己的话出菜单", rows == ["复制", "改一改再发"], str(rows))
        J("closeSheet()"); pg.wait_for_timeout(400)
        # 轻点不出菜单
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": box["x"] + 10, "y": box["y"] + 10}]})
        pg.wait_for_timeout(120)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(700)
        check("轻点不出菜单", J("!document.querySelector('#app-sheet').classList.contains('open')"))

        # 没回上来：气泡里重试
        pg.route("**/messages/stream", lambda r: r.abort())
        J("sendText('hello there')"); pg.wait_for_timeout(1500)
        check("失败时 Iris 气泡里有重试", J("!!document.querySelector('#vs-captions .vs-retry')"))
        shot("retry")
        turns = J("document.querySelectorAll('#vs-captions .vs-turn').length")
        pg.click("#vs-captions .vs-retry"); pg.wait_for_timeout(1500)
        check("点重试：旧的这一轮撤掉、重新发", J("document.querySelectorAll('#vs-captions .vs-turn').length") == turns
              and J("document.querySelectorAll('#vs-captions .vs-retry').length") == 1)
        pg.unroute("**/messages/stream")
        print("   errors:", errs[:3])
        if errs:
            fails.append(theme + " errors")
        ctx.close()

    # 新账号第一次进来：Iris 自我介绍
    for theme in ("dark", "light"):
        ctx = b.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True, device_scale_factor=2)
        ctx.add_init_script(f"try{{localStorage.setItem('theme','{theme}')}}catch(e){{}}")
        pg = ctx.new_page()
        pg.set_default_timeout(8000)
        pg.goto(AB + "/login"); pg.wait_for_timeout(800)
        pg.screenshot(path=str(OUT / f"account_login_{theme}.png"))
        pg.get_by_role("button", name="创建账号", exact=True).click()
        name = "ui_" + uuid.uuid4().hex[:8]
        pg.fill("#username", name); pg.fill("#password", "safe-password1"); pg.fill("#confirm", "safe-password1")
        pg.click("#account-submit"); pg.locator("#recovery-result").wait_for(state="visible")
        pg.screenshot(path=str(OUT / f"account_code_{theme}.png"))
        pg.click("#saved"); pg.wait_for_timeout(3500)
        intro = pg.evaluate("document.querySelector('#vs-captions .intro')?.innerText || ''")
        check(f"新账号首页有自我介绍（{theme}）", "我是 Iris" in intro)
        pg.screenshot(path=str(OUT / f"first_run_{theme}.png"))
        ctx.close()
    b.close()
print("失败：", fails or "无")
raise SystemExit(1 if fails else 0)
