"""Local mock only: actual replacement UI and touch boundary feedback."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE=os.environ.get('BASE','http://127.0.0.1:8798')
assert BASE.startswith('http://127.0.0.1:')
OUT=Path('output/chat-rewrite');OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860},is_mobile=True,has_touch=True)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    cid=page.request.post(BASE+'/api/conversations').json()['id']
    pair=page.request.post(f'{BASE}/api/conversations/{cid}/messages',multipart={'text':'原来的问题'}).json()
    later=page.request.post(f'{BASE}/api/conversations/{cid}/messages',multipart={'text':'后面的对话保留'}).json()
    uid=pair['user']['id']
    page.goto(BASE);page.wait_for_function("typeof captionReader!=='undefined' && currentPage==='home'")
    page.evaluate("async id=>{state.convId=id;state.awake=true;renderStream((await api('/api/conversations/'+id)).messages)}",cid)
    page.evaluate('(id)=>rewriteMessage(id)',uid)
    assert page.locator(f'#vs-captions [data-message-id="{uid}"] textarea').is_visible()
    assert not page.locator('.sheet-panel').is_visible()
    assert page.get_by_label('修改后的问题').evaluate('el=>getComputedStyle(el).userSelect')=='text'
    assert page.locator('#vs-captions').evaluate('el=>getComputedStyle(el).maskImage')=='none'
    page.get_by_label('修改后的问题').fill('修改后的问题')
    page.screenshot(path=str(OUT/'rewrite-editor.png'))
    page.evaluate("document.documentElement.dataset.theme='light'")
    page.screenshot(path=str(OUT/'rewrite-editor-light.png'))
    page.evaluate("document.documentElement.dataset.theme='dark'")
    page.get_by_role('button',name='发送',exact=True).click()
    page.wait_for_function("!state.sending")
    assert page.locator(f'#vs-captions [data-message-id="{uid}"]').inner_text()=='修改后的问题'
    messages=page.request.get(f'{BASE}/api/conversations/{cid}').json()['messages']
    assert len(messages)==4 and messages[2]['text']=='后面的对话保留'
    # Failed request preserves the draft; never goes through append /messages/stream.
    page.evaluate('(id)=>rewriteMessage(id)',uid)
    page.get_by_label('修改后的问题').fill('保留失败修改稿')
    page.route(f'**/api/messages/{uid}/rewrite',lambda route:route.fulfill(status=502,json={'detail':'模拟模型失败'}) if route.request.method=='POST' else route.continue_())
    page.get_by_role('button',name='发送',exact=True).click()
    page.wait_for_function("!state.sending")
    assert page.get_by_label('修改后的问题').input_value()=='保留失败修改稿'
    assert len(page.request.get(f'{BASE}/api/conversations/{cid}').json()['messages'])==4
    page.get_by_role('button',name='取消',exact=True).click();page.wait_for_timeout(400)
    assert page.locator(f'#vs-captions [data-message-id="{uid}"]').inner_text()=='修改后的问题'
    assert not page.locator('.editing-message').count()
    print('PASS original IDs/position, later turn retained, failure keeps draft without appending')
    page.evaluate("""()=>{renderStream(Array.from({length:40},(_,i)=>({id:90000+i,role:i%2?'assistant':'user',text:'测试滚动边界的足够长的文字。'.repeat(8)})));} """)
    page.wait_for_timeout(200)
    touch=page.context.new_cdp_session(page)
    for bottom in [True,False]:
        page.evaluate('(bottom)=>{let b=document.querySelector("#vs-captions");b.scrollTop=bottom?b.scrollHeight:0}',bottom)
        page.wait_for_timeout(100)
        rect=page.locator('#vs-captions').bounding_box()
        x=rect['x']+rect['width']/2;y=rect['y']+rect['height']/2
        touch.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':x,'y':y}]})
        for step in range(1,6):
            touch.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':x,'y':y+(-1 if bottom else 1)*step*12}]})
        translate=page.locator('#vs-captions').evaluate('el=>el.style.translate')
        assert translate and translate!='0px 0px',translate
        page.screenshot(path=str(OUT/f'bounce-{bottom}.png'))
        touch.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
        page.wait_for_timeout(500)
        assert page.locator('#vs-captions').evaluate('el=>el.style.translate')==''
    page.emulate_media(reduced_motion='reduce')
    page.locator('#vs-captions').evaluate("el=>el.dispatchEvent(new WheelEvent('wheel',{deltaY:-200,bubbles:true}))")
    assert page.locator('#vs-captions').evaluate('el=>el.style.translate')==''
    assert not errors,errors
    print('PASS top/bottom touch bounce, settles, reduced motion, no JS errors')
    browser.close()
