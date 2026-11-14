"""本地 mock 下检查长按菜单与单条消息垃圾箱；不调用真实模型。"""
import os
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = os.environ.get('BASE', 'http://127.0.0.1:8798')
if not BASE.startswith(('http://127.0.0.1:', 'http://localhost:')):
    raise SystemExit('Only local mock servers are supported')
OUT = Path(os.environ.get('OUT', Path(__file__).resolve().parents[2]/'output'/'message-trash'))
OUT.mkdir(parents=True, exist_ok=True)
baseline = '--baseline' in sys.argv
if not baseline:
    # Current UX uses tap tools; retain --baseline for the historical bottom sheet.
    import runpy
    runpy.run_path(str(Path(__file__).with_name('message_tap_actions.py')),run_name='__main__')
    raise SystemExit(0)

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    for theme in ('light', 'dark'):
        page = browser.new_page(viewport={'width':400,'height':860}, is_mobile=True, has_touch=True, device_scale_factor=2)
        page.add_init_script(f"localStorage.setItem('theme','{theme}')")
        errors=[]
        page.on('pageerror', lambda error: errors.append(str(error)))
        touch = page.context.new_cdp_session(page)
        def hold(locator):
            locator.scroll_into_view_if_needed()
            r = locator.bounding_box()
            touch.send('Input.dispatchTouchEvent', {'type':'touchStart','touchPoints':[{'x':r['x']+15,'y':r['y']+min(15,r['height']/2)}]})
            page.wait_for_timeout(550)
            touch.send('Input.dispatchTouchEvent', {'type':'touchEnd','touchPoints':[]})
        cid=page.request.post(BASE+'/api/conversations').json()['id']
        response=page.request.post(f'{BASE}/api/conversations/{cid}/messages', multipart={'text':'这是需要保留的测试问题'})
        assert response.ok, response.text()
        pair=response.json()
        page.goto(BASE)
        page.wait_for_function("typeof currentPage!=='undefined' && currentPage==='home'")
        page.evaluate("async id=>{state.convId=id;renderStream((await api('/api/conversations/'+id)).messages);}",cid)
        page.wait_for_timeout(500)
        bubble=page.locator('#vs-card')
        bubble.scroll_into_view_if_needed()
        rect=bubble.bounding_box()
        page.mouse.move(rect['x']+rect['width']/2,rect['y']+min(25,rect['height']/2))
        page.mouse.down()
        page.wait_for_timeout(200)
        transform=bubble.evaluate('(el)=>getComputedStyle(el).transform')
        page.wait_for_timeout(350)
        page.mouse.up()
        if baseline:
            assert page.locator('.sheet-panel').is_visible()
            print('BASELINE',theme,'bottom sheet, pressed transform:',transform)
            page.screenshot(path=str(OUT/f'before-{theme}.png'))
        else:
            assert transform=='none',transform
            menu=page.locator('.message-menu')
            assert menu.is_visible()
            assert bubble.evaluate('(el)=>getComputedStyle(el).userSelect')=='none'
            assert bubble.evaluate('(el)=>getComputedStyle(el).outlineStyle')=='none'
            assert page.evaluate("getSelection().toString()") == ''
            assert bubble.evaluate("el=>!el.dispatchEvent(new Event('selectstart',{bubbles:true,cancelable:true}))")
            # Only message selection is suppressed; editable composer remains native.
            assert page.locator('#hc-input').evaluate("el=>el.dispatchEvent(new Event('selectstart',{bubbles:true,cancelable:true}))")
            bounds=menu.bounding_box()
            assert bounds['x']>=8 and bounds['x']+bounds['width']<=392
            assert bounds['y']>=8 and bounds['y']+bounds['height']<=852
            page.screenshot(path=str(OUT/f'menu-{theme}.png'))
            menu.get_by_role('button',name='移入垃圾箱',exact=True).click()
            page.wait_for_function('(id)=>!document.querySelector(`#vs-captions [data-message-id="${id}"]`)',arg=pair['assistant']['id'])
            assert page.locator(f'#vs-captions [data-message-id="{pair["user"]["id"]}"]').count()==1
            page.evaluate("showPage('settings')")
            page.get_by_role('button',name='垃圾箱',exact=False).click()
            page.locator(f'[data-trash-id="{pair["assistant"]["id"]}"]').wait_for()
            page.screenshot(path=str(OUT/f'trash-{theme}.png'))
            page.locator(f'[data-trash-id="{pair["assistant"]["id"]}"]').get_by_role('button',name='恢复',exact=True).click()
            page.wait_for_timeout(200)
            restored=page.request.get(f'{BASE}/api/conversations/{cid}').json()['messages']
            assert [m['id'] for m in restored]==[pair['user']['id'],pair['assistant']['id']]
            page.evaluate("showPage('home')")
            # Real touch release must not click a menu item. Back closes only the menu.
            hold(page.locator('#vs-captions .vs-line.you').last)
            assert page.locator('.message-menu').is_visible()
            page.evaluate('irisBack()')
            assert page.locator('.message-menu').count()==0
            assert page.evaluate('currentPage')=='home'
            page.route('**/api/today/welcome', lambda route: route.fulfill(json={'message':{'id':906,'role':'assistant','text':'欢迎回来'}}))
            page.evaluate('welcomeBack()')
            assert page.locator('#vs-captions [data-message-id="906"]').count()==1
            # Adjacent assistant replies after deleting a user keep their own IDs.
            page.evaluate("""()=>renderStream([
              {id:901,role:'assistant',text:'First retained reply'},
              {id:902,role:'assistant',text:'Second retained reply'},
              {id:903,role:'user',text:'',image_urls:['/static/icon.svg']},
              {id:904,role:'assistant',text:'',markers:[{kind:'play',gap_id:1}]}
            ])""")
            assert page.locator('#vs-captions [data-message-id]').count()==4
            for mid in (903,904):
                target=page.locator(f'#vs-captions [data-message-id="{mid}"]')
                hold(target if mid==903 else target.locator('..'))
                assert page.locator('.message-menu').get_by_role('button',name='移入垃圾箱').is_visible()
                assert page.locator('#lightbox').count()==0
                page.evaluate('irisBack()')
            # History bubbles use the same menu and fit the visible narrow viewport.
            page.set_viewport_size({'width':320,'height':420})
            page.evaluate("showPage('chat')")
            page.wait_for_timeout(500)
            page.evaluate("$('#messages').replaceChildren(buildMessage({id:905,role:'user',text:'历史消息'}))")
            hold(page.locator('#messages .msg').last)
            bounds=page.locator('.message-menu').bounding_box()
            assert 8<=bounds['x'] and bounds['x']+bounds['width']<=312
            assert 8<=bounds['y'] and bounds['y']+bounds['height']<=412
            page.evaluate("document.querySelector('#messages').dispatchEvent(new Event('scroll'))")
            assert page.locator('.message-menu').count()==0
            assert not errors,errors
            print('PASS',theme,'anchored menu, no scaling, single-message trash and restore')
        page.close()
    browser.close()
