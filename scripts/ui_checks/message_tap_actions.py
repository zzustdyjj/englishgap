"""Local mock only: tap tools, native selection, no layout movement."""
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE='http://127.0.0.1:8798'
with sync_playwright() as p:
    browser=p.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860},is_mobile=True,has_touch=True)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    cid=page.request.post(BASE+'/api/conversations').json()['id']
    pair=page.request.post(f'{BASE}/api/conversations/{cid}/messages',multipart={'text':'需要编辑的测试问题'}).json()
    page.goto(BASE);page.wait_for_function("typeof captionReader!=='undefined'")
    page.evaluate("async id=>{state.convId=id;renderStream((await api('/api/conversations/'+id)).messages)}",cid)
    page.wait_for_timeout(250)
    ai=page.locator('#vs-ai');user=page.locator('#vs-you')
    for theme in ['dark','light']:
        page.evaluate('(t)=>document.documentElement.dataset.theme=t',theme)
        before=ai.bounding_box()
        ai.click()
        bar=page.locator('.message-tools')
        assert bar.is_visible()
        assert bar.locator('button').evaluate_all('(els)=>els.map(e=>e.ariaLabel)')==['朗读','复制','更多']
        assert ai.bounding_box()==before
        page.wait_for_timeout(150)
        assert ai.evaluate('el=>getComputedStyle(el).userSelect')=='text'
        assert ai.evaluate("el=>el.dispatchEvent(new Event('selectstart',{bubbles:true,cancelable:true}))")
        assert ai.evaluate("el=>el.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}))")
        ai.click()
        page.wait_for_timeout(150)
        Path('output/message-tools').mkdir(parents=True,exist_ok=True)
        page.screenshot(path=f'output/message-tools/{theme}.png')
        assert bar.bounding_box()['y']>=ai.bounding_box()['y']+ai.bounding_box()['height']
        page.evaluate("window.testCopied='';navigator.clipboard.writeText=async text=>{window.testCopied=text}")
        bar.get_by_label('复制',exact=True).click()
        page.wait_for_function("window.testCopied.length>0")
        assert bar.get_by_label('已复制',exact=True).is_visible()
        page.evaluate("()=>{window.savedReadAloud=readAloud;readAloud=()=>{window.testSpeaking=true;return new Promise(resolve=>{window.finishTestReading=resolve})}}")
        bar.get_by_label('朗读',exact=True).click()
        assert bar.get_by_label('停止朗读',exact=True).is_visible()
        bar.get_by_label('停止朗读',exact=True).click()
        assert bar.get_by_label('朗读',exact=True).is_visible()
        page.evaluate('finishTestReading();readAloud=savedReadAloud')
        user.click()
        assert bar.locator('button').evaluate_all('(els)=>els.map(e=>e.ariaLabel)')==['复制','编辑消息','更多']
        bar.get_by_label('编辑消息',exact=True).click()
        user.locator('textarea').wait_for(state='visible')
        page.get_by_role('button',name='取消',exact=True).click()
        user.click();bar.get_by_label('更多',exact=True).click()
        assert page.locator('.message-menu button').all_text_contents()==['移入垃圾箱']
        page.evaluate('MessageActions.close();closeMessageTools()')
        # Holding must not open a custom menu; leaving native text selection possible.
        user.dispatch_event('pointerdown',{'pointerId':7,'isPrimary':True,'button':0,'clientX':200,'clientY':400})
        page.wait_for_timeout(600)
        user.dispatch_event('pointerup',{'pointerId':7,'isPrimary':True,'button':0,'clientX':200,'clientY':400})
        assert not page.locator('.message-menu').count()
        user.click();page.evaluate("document.querySelector('#vs-captions').dispatchEvent(new Event('scroll'))")
        assert not bar.count()
    # Unpersisted streamed text still needs a stable stop identity, and reopening
    # the toolbar during playback must update the currently visible button on end.
    page.evaluate("()=>{window.savedId=document.querySelector('#vs-ai').dataset.messageId;delete document.querySelector('#vs-ai').dataset.messageId;window.savedReadAloud=readAloud;readAloud=()=>new Promise(resolve=>{window.finishTestReading=resolve})}")
    ai.click();page.locator('.message-tools').get_by_label('朗读',exact=True).click()
    page.locator('.message-tools').get_by_label('停止朗读',exact=True).click()
    assert page.evaluate('messagePlayback===null')
    page.evaluate('finishTestReading()')
    page.locator('.message-tools').get_by_label('朗读',exact=True).click()
    page.evaluate('closeMessageTools()');ai.click()
    assert page.locator('.message-tools').get_by_label('停止朗读',exact=True).is_visible()
    page.evaluate('finishTestReading()')
    page.locator('.message-tools').get_by_label('朗读',exact=True).wait_for()
    page.evaluate("()=>{readAloud=savedReadAloud;document.querySelector('#vs-ai').dataset.messageId=savedId;dragStart('home',100,300,null,123)}")
    ai.dispatch_event('selectstart')
    assert page.evaluate('nav.drag===null')
    user.click();page.locator('.message-tools').get_by_label('更多',exact=True).click()
    page.get_by_role('button',name='移入垃圾箱',exact=True).click()
    page.wait_for_function('(id)=>!document.querySelector(`[data-message-id="${id}"]`)',arg=pair['user']['id'])
    assert len(page.request.get(f'{BASE}/api/conversations/{cid}').json()['messages'])==1
    assert not errors,errors
    print('PASS tap actions, no jump, native selection, inline edit, scroll dismiss, single-message trash, themes')
    browser.close()
