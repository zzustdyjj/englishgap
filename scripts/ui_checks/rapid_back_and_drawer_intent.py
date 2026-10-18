"""快速返回、卡片动画中的重新打开、抽屉拖动/取消，以及超过六天的历史列表。临时库 + mock 即可。"""
import json
import os
from pathlib import Path
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
BASE = os.environ.get("BASE", "http://127.0.0.1:8001")
OUT = Path(os.environ.get("OUT", REPO / "output"))
OUT.mkdir(parents=True, exist_ok=True)
password = os.environ.get("ACCESS_PASSWORD") or dotenv_values(Path(os.environ.get("UI_ENV_FILE", REPO / ".env"))).get("ACCESS_PASSWORD") or ""
fails = []
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="msedge")
    context = browser.new_context(viewport={"width": 400, "height": 860}, has_touch=True, is_mobile=True)
    theme = os.environ.get("UI_THEME", "dark")
    context.add_init_script("localStorage.setItem('theme', " + json.dumps(theme) + ")")
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE + "/login")
    if page.locator("input[type=password]").count():
        page.fill("input[type=password]", password)
        page.keyboard.press("Enter")
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    J = page.evaluate

    def check(label, passed):
        print(f"{'✓' if passed else '✗'} {label}", flush=True)
        if not passed:
            fails.append(label)

    J("showPage('gaps'); showSheet(h('p', {}, '快速返回'))")
    page.wait_for_timeout(100)
    J("window.irisBack(); window.irisBack()")
    check("卡片关闭后第二次返回立即拉出功能栏", J("document.body.classList.contains('drawer-open')"))
    page.wait_for_timeout(400)
    J("showPage('gaps'); showSheet(h('p', {}, '还没展开就返回')); closeSheet()")
    page.wait_for_timeout(400)
    check("首帧前关卡片不会被动画重新打开", J("document.querySelector('#app-sheet').classList.contains('hidden')"))

    J("showSheet(h('p', {}, '旧内容'))")
    page.wait_for_timeout(100)
    J("closeSheet()")
    page.wait_for_timeout(80)
    J("showSheet(h('p', {}, '新内容'))")
    page.wait_for_timeout(400)
    check("退场动画中重新打开卡片仍然可见", J("document.querySelector('#app-sheet').classList.contains('open') && !document.querySelector('#app-sheet').classList.contains('hidden')"))
    J("closeSheet(); showPage('home'); document.body.classList.add('drawer-open')")
    page.wait_for_timeout(800)

    # 指针生命周期由 DOM 事件复现；实际触屏滑动仍由其他检查里的 CDP 覆盖。
    def pointer_sequence(events):
        return J("""(events) => {
          const el = document.querySelector('#nav-history'), r = el.getBoundingClientRect();
          const before = drawerHist.open;
          for (const [type, dx] of events) el.dispatchEvent(new PointerEvent(type, {
            bubbles:true, pointerId:9, pointerType:'touch', isPrimary:true,
            clientX:r.x+60+dx, clientY:r.y+r.height/2, button:0, buttons:type==='pointerup'?0:1
          }));
          return drawerHist.open === before;
        }""", events)

    check("按钮上拖远再回原处不算点按", pointer_sequence([['pointerdown',0],['pointermove',35],['pointermove',0],['pointerup',0]]))
    page.wait_for_timeout(200)
    check("取消过的手势不触发按钮", pointer_sequence([['pointerdown',0],['pointercancel',0],['pointerup',0]]))
    page.wait_for_timeout(500)

    # 宽屏没有导航拖动的全局 click 吞掉逻辑，需要验证浏览器真正补发的鼠标 click。
    page.set_viewport_size({"width": 1100, "height": 860})
    page.wait_for_timeout(150)
    before = J("drawerHist.open")
    box = page.locator('#nav-history').bounding_box()
    x, y = box['x'] + 70, box['y'] + box['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 35, y, steps=4)
    page.mouse.move(x, y, steps=4)
    page.mouse.up()
    check("宽屏鼠标拖回原处的原生点击也不会误触", J("drawerHist.open") == before)
    page.set_viewport_size({"width": 400, "height": 860})
    J("document.body.classList.add('drawer-open')")
    page.wait_for_timeout(800)
    days = [{"day": f"2026-09-{30-i:02d}", "title":f"第 {i+1} 天", "topic":"历史分页检查", "conversation_id":1000+i} for i in range(17)]
    page.route("**/api/days", lambda route: route.fulfill(json=days))
    J("toggleDrawerHistory(false); toggleDrawerHistory(true)")
    page.wait_for_function("document.querySelectorAll('.dh-item').length === 6")
    check("历史初始只显示六天", page.locator('.dh-item').count() == 6)
    page.locator('.dh-actions button').first.tap()
    check("展开更多后显示十六天", page.locator('.dh-item').count() == 16)
    check("列表重绘后的补发点击不会打开对话", J("currentPage === 'home' && document.body.classList.contains('drawer-open')"))
    page.locator('.dh-actions button').first.tap()
    check("最后一页显示十七天且不再有更多", page.locator('.dh-item').count() == 17 and page.locator('.dh-actions button').count() == 1)
    page.locator('.dh-actions button').last.tap()
    page.wait_for_function("document.querySelector('#drawer-history').hidden")  # 收起现在会先柔和退场。
    check("长列表可以收起", J("document.querySelector('#drawer-history').hidden"))
    check("没有脚本异常", not errors)
    page.screenshot(path=str(OUT / f'rapid_back_drawer_{theme}.png'))
    browser.close()
print("失败：", fails or "无")
raise SystemExit(bool(fails))
