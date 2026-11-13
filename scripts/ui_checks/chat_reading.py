"""Local mock: preserve history while replies/images/keyboard change layout."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE=os.environ.get('BASE','http://127.0.0.1:8798')
assert BASE.startswith('http://127.0.0.1:')
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860},is_mobile=True,has_touch=True)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_function("typeof captionReader!=='undefined' && currentPage==='home'")
    page.evaluate("""() => {
      state.awake=true;
      renderStream(Array.from({length:40},(_,i)=>({id:90000+i,role:i%2?'assistant':'user',text:'第'+i+'条：这是足够长的一条消息，用来检查阅读历史时是否稳定。'.repeat(3)})));
    }""")
    page.wait_for_timeout(200)
    page.evaluate("""() => {
      const box=document.querySelector('#vs-captions');box.scrollTop=box.scrollHeight/2;
    }""")
    page.wait_for_timeout(120)
    page.evaluate("""() => {
      const box=document.querySelector('#vs-captions'),y=box.getBoundingClientRect().top;
      window.readAnchor=[...box.children].find(el=>el.getBoundingClientRect().bottom>y+1);
      window.readOffset=readAnchor.getBoundingClientRect().top-y;
      newTurn();caption('you','新的问题');captionAi('这是新回答。'.repeat(50));
    }""")
    page.wait_for_timeout(150)
    def offset():return page.evaluate("readAnchor.getBoundingClientRect().top-document.querySelector('#vs-captions').getBoundingClientRect().top-readOffset")
    assert abs(offset())<2,('new reply moved history',offset())
    assert page.locator('#home>.chat-latest').is_visible()
    page.evaluate("""() => {
      const img=document.createElement('img');img.style.display='block';img.style.width='150px';
      document.querySelector('#vs-captions .vs-turn').prepend(img);
      window.lateImage=img;
    }""")
    page.wait_for_timeout(80)
    page.evaluate("lateImage.src='data:image/svg+xml,'+encodeURIComponent('<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"150\" height=\"240\"></svg>')")
    page.wait_for_timeout(200)
    assert abs(offset())<2,('image moved history',offset())
    page.evaluate("openComposer();document.documentElement.style.setProperty('--kb','280px')")
    page.wait_for_timeout(200)
    assert abs(offset())<2,('keyboard moved history',offset())
    page.evaluate("document.documentElement.style.setProperty('--kb','0px');closeComposer()")
    page.wait_for_timeout(220)
    assert abs(offset())<2,('keyboard close moved history',offset())
    page.locator('#home>.chat-latest').click()
    page.wait_for_timeout(100)
    assert page.evaluate("(()=>{let b=document.querySelector('#vs-captions');return b.scrollHeight-b.scrollTop-b.clientHeight<2})()")
    page.evaluate("""() => {
      const box=document.querySelector('#vs-captions');
      captionAi('正在增长的长回答。'.repeat(120));
      box.dispatchEvent(new WheelEvent('wheel',{deltaY:-220,bubbles:true}));
      box.scrollTop-=220;box.dispatchEvent(new Event('scroll'));
      window.raceTop=box.scrollTop;
    }""")
    page.wait_for_timeout(150)
    assert page.evaluate("Math.abs(document.querySelector('#vs-captions').scrollTop-raceTop)<2"), 'stream growth must not undo deliberate scroll in same frame'
    page.locator('#home>.chat-latest').click()
    page.wait_for_timeout(100)
    page.evaluate("captionAi('继续增长的回答。'.repeat(90))")
    page.wait_for_timeout(150)
    assert page.evaluate("(()=>{let b=document.querySelector('#vs-captions');return b.scrollHeight-b.scrollTop-b.clientHeight<2})()")
    print('PASS history anchor, late image, keyboard insets, new-reply jump and bottom following')
    # A long message must open beside the press, not beyond the visible message end.
    page.evaluate("""() => {
      const bubble=document.querySelector('#vs-ai');bubble.dataset.raw='长消息';
      bubbleMenu('ai','长消息',bubble,bubble,{x:200,y:400});
    }""")
    bounds=page.locator('.message-menu').bounding_box()
    assert bounds['y']>=8 and bounds['y']+bounds['height']<=852
    assert abs(bounds['y']+bounds['height']-400)<25 or abs(bounds['y']-400)<25
    page.evaluate('MessageActions.close()')
    # Programmatic/inertial scrolling also cancels a pending hold.
    page.evaluate("""() => {
      const el=document.querySelector('#vs-ai');
      el.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,pointerId:88,isPrimary:true,button:0,clientX:180,clientY:400}));
      document.querySelector('#vs-captions').dispatchEvent(new Event('scroll'));
    }""")
    page.wait_for_timeout(550)
    assert page.locator('.message-menu').count()==0
    page.evaluate("showPage('chat')")
    page.wait_for_timeout(350)
    page.evaluate("""() => {
      document.querySelector('#messages').replaceChildren(...Array.from({length:35},(_,i)=>buildMessage({id:91000+i,role:i%2?'assistant':'user',text:'文档聊天第'+i+'条。'.repeat(25)})));
      messageReader.reset();
    }""")
    page.wait_for_timeout(120)
    page.evaluate('window.scrollTo(0,document.scrollingElement.scrollHeight/2)')
    page.wait_for_timeout(100)
    before=page.evaluate('scrollY')
    page.evaluate("document.querySelector('#messages').append(buildMessage({role:'assistant',text:'新的答复'.repeat(80)}));scrollToBottom()")
    page.wait_for_timeout(150)
    assert abs(page.evaluate('scrollY')-before)<2
    assert page.locator('body>.chat-latest').is_visible()
    page.evaluate("document.querySelector('#text-input').focus({preventScroll:true});document.querySelector('#text-input').value='保留草稿';irisBack()")
    assert page.evaluate("currentPage==='chat' && document.activeElement!==document.querySelector('#text-input') && document.querySelector('#text-input').value==='保留草稿'")
    print('PASS document chat history and back blurs input without navigation or losing draft')
    out=Path('output/chat-reading');out.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=str(out/'home.png'))
    assert not errors,errors
    print('PASS menu bounds and scroll cancels hold')
    browser.close()
