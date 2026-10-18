"""历史列表错落展开、柔和收起和中途打断；临时库 + mock，不修改对话。"""
import os
from pathlib import Path
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
BASE = os.environ.get('BASE', 'http://127.0.0.1:8001')
OUT = Path(os.environ.get('OUT', REPO/'output')); OUT.mkdir(parents=True, exist_ok=True)
password = dotenv_values(Path(os.environ.get('UI_ENV_FILE', REPO/'.env'))).get('ACCESS_PASSWORD') or ''
fails = []
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    context = browser.new_context(viewport={'width':400,'height':860}, has_touch=True, is_mobile=True)
    page = context.new_page()
    errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(BASE+'/login')
    if page.locator('input[type=password]').count():
        page.fill('input[type=password]', password); page.keyboard.press('Enter')
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    J = page.evaluate
    def check(label, ok):
        print(('✓ ' if ok else '✗ ')+label, flush=True)
        if not ok: fails.append(label)
    J("document.body.classList.add('drawer-open');toggleDrawerHistory(true)")
    page.wait_for_function("document.querySelectorAll('.dh-item').length >= 3")
    page.wait_for_timeout(850)
    J('toggleDrawerHistory(false)'); page.wait_for_timeout(500)
    # 在真实动画的中途取样，避免运行机器快慢改变断言时刻。
    J("""toggleDrawerHistory(true);
      document.querySelector('#drawer-history').getAnimations({subtree:true}).forEach(a=>{a.pause();a.currentTime=90;});""")
    check('展开经过中间高度，而非整块突然出现', J("""()=>{
      const b=document.querySelector('#drawer-history');return b.offsetHeight>0 && b.offsetHeight<b.scrollHeight;
    }"""))
    check('历史条目由上到下错落淡入', J("""()=>{
      const rows=[...document.querySelectorAll('.dh-item')];
      return +getComputedStyle(rows[0]).opacity > +getComputedStyle(rows[2]).opacity+.05;
    }"""))
    check('后台刷新不重建相同条目或重播动效', J("""()=>{
      const row=document.querySelector('.dh-item'),opacity=getComputedStyle(row).opacity;
      renderDrawerHistory();return row===document.querySelector('.dh-item') && opacity===getComputedStyle(row).opacity;
    }"""))
    page.screenshot(path=str(OUT/'history-opening.png'))
    J("document.querySelector('#drawer-history').getAnimations({subtree:true}).forEach(a=>a.play())")
    page.wait_for_timeout(650)
    J("""toggleDrawerHistory(false);
      document.querySelector('#drawer-history').getAnimations({subtree:true}).forEach(a=>{a.pause();a.currentTime=70;});""")
    check('收起途中保留可见内容，而非立刻隐藏', J("!document.querySelector('#drawer-history').hidden && document.querySelector('#drawer-history').offsetHeight>0"))
    check('再次展开从当前高度接续，不跳回起点', J("""()=>{
      const b=document.querySelector('#drawer-history'),height=b.getBoundingClientRect().height;
      toggleDrawerHistory(true);return !b.hidden && Math.abs(b.getBoundingClientRect().height-height)<1;
    }"""))
    page.wait_for_timeout(700)
    check('旧收起动画不会在重新展开后把列表隐藏', J("!document.querySelector('#drawer-history').hidden && document.querySelector('#nav-history').getAttribute('aria-expanded')==='true'"))
    J('toggleDrawerHistory(false)'); page.wait_for_timeout(500)
    check('收起完成后释放列表空间', J("document.querySelector('#drawer-history').hidden"))
    # 不等动画完成，用实际触摸点已露出的第一条对话。
    J('toggleDrawerHistory(true)'); page.wait_for_timeout(65)
    box=page.locator('.dh-item').first.bounding_box()
    cdp=context.new_cdp_session(page)
    cdp.send('Input.dispatchTouchEvent', {'type':'touchStart','touchPoints':[{'x':box['x']+45,'y':box['y']+box['height']/2}]})
    cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd','touchPoints':[]})
    page.wait_for_timeout(100)
    check('展开途中露出的条目可立即点开', J("currentPage==='history' && !document.body.classList.contains('drawer-open')"))
    page.emulate_media(reduced_motion='reduce');page.reload()
    page.wait_for_function("typeof currentPage !== 'undefined' && currentPage === 'home'")
    J("toggleDrawerHistory(true)");page.wait_for_timeout(100)
    J('toggleDrawerHistory(false)')
    check('减少动态效果时立即收起', J("document.querySelector('#drawer-history').hidden"))
    J('toggleDrawerHistory(true)')
    check('减少动态效果时立即展开且没有延迟动效', J("!document.querySelector('#drawer-history').hidden && document.querySelector('#drawer-history').getAnimations({subtree:true}).length===0"))
    check('没有脚本异常', not errors)
    browser.close()
print('失败：', fails or '无')
raise SystemExit(bool(fails))
