"""Local mock: background press and decorative words during calls; no microphone."""
from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    page = browser.new_page(viewport={'width': 400, 'height': 860}, device_scale_factor=2)
    page.add_init_script("""window.irisWords=[];
      const original=CanvasRenderingContext2D.prototype.fillText;
      CanvasRenderingContext2D.prototype.fillText=function(text,...args){
        if(this.canvas.classList.contains('iris-overlay')) window.irisWords.push(text);
        return original.call(this,text,...args);
      };""")
    page.goto('http://127.0.0.1:8796')
    page.wait_for_function("typeof Iris !== 'undefined' && currentPage==='home'")
    for theme in ['dark', 'light']:
        page.evaluate("theme=>document.documentElement.dataset.theme=theme", theme)
        box=page.locator('.iris-hit').bounding_box()
        page.mouse.move(box['x']+box['width']/2, box['y']+box['height']/2)
        page.mouse.down()
        assert page.locator('.iris-hit').evaluate("el=>getComputedStyle(el).backgroundColor") == 'rgba(0, 0, 0, 0)'
        page.mouse.move(0,0)
        page.mouse.up()
    page.evaluate("Iris.setMode('sleep'); Iris.show(true); Iris.recall([{text:'historicalword'}]);")
    page.wait_for_function("irisWords.includes('historicalword')")
    page.evaluate("state.awake=true;Iris.setCallActive(true);Iris.setMode('sleep');irisWords=[];Iris.recall([{text:'stale recall'}]);")
    page.wait_for_timeout(300)
    assert page.evaluate('irisWords.length')==0, 'call guard must suppress words even before visual mode catches up'
    # A call may pause animation (lock screen); entry must erase the full backing
    # canvas even if a resize reset its transform to identity at DPR > 1.
    assert page.evaluate('''() => {
      const c=document.querySelector('.iris-overlay'),ctx=c.getContext('2d');
      ctx.setTransform(1,0,0,1,0,0);ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height);
      Iris.setCallActive(true);
      return ctx.getImageData(c.width-1,c.height-1,1,1).data[3]===0;
    }''')
    for mode in ['awake','listening','thinking','speaking']:
        page.evaluate("mode=>{state.awake=true;Iris.setMode(mode);irisWords=[];Iris.seed(['historicalword']);Iris.recall([{text:'old gap'}]);Iris.say('delayedword',0);}",mode)
        page.wait_for_timeout(250)
        assert page.evaluate('irisWords.length') == 0, mode
    page.evaluate("state.awake=false;Iris.setCallActive(false);Iris.setMode('sleep');Iris.recall([{text:'historicalword'}]);")
    page.wait_for_function("irisWords.includes('historicalword')")
    browser.close()
    print('PASS transparent background press; sleeping words preserved; active call words suppressed')


