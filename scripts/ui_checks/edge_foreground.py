"""本地 mock 检查截图回到 App 后的准备、失败保图重试与取消；不调用真实麦克风。"""
import os
from playwright.sync_api import sync_playwright

BASE = os.environ.get('BASE', 'http://127.0.0.1:8796')
if not BASE.startswith(('http://127.0.0.1:', 'http://localhost:')):
    raise SystemExit('Only local mock servers are supported')
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel='msedge')
    page = browser.new_page(viewport={'width':400, 'height':860}, is_mobile=True, has_touch=True)
    errors=[]
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.goto(BASE)
    page.wait_for_function("typeof currentPage!=='undefined' && currentPage==='home'")
    page.evaluate("""() => {
      window.testQuestion={id:100,foreground:true,image:'YWJj',hadCall:false,wasMuted:false};
      window.Capacitor={isNativePlatform:()=>true,Plugins:{Iris:new Proxy({takeEdge:async()=>window.testQuestion,edgeReady:async({id,success,error})=>{
        if(!success)cancelEdgeQuestion(id,error||'麦克风没能开启');
      }},{get:(o,k)=>o[k]||(()=>Promise.resolve({}))})}};
      ensureConversation=()=>new Promise(r=>window.releaseConversation=r);
      hfStart=async()=>{};
      window.asking=takeEdgeQuestion();
    }""")
    page.wait_for_function("typeof window.releaseConversation==='function'")
    assert page.locator('#hc-refs .hc-ref').count()==1
    assert '正在' in page.locator('#edge-feedback').inner_text(timeout=2000)
    page.evaluate("async()=>{window.releaseConversation();await window.asking;}")
    assert page.locator('#hc-refs .hc-ref').count()==1, '失败不能丢掉截图'
    assert page.locator('#edge-feedback button').inner_text()=='重新开麦'
    page.evaluate("""() => {ensureConversation=async()=>{};hfStart=async()=>{hf.on=true;hf.muted=false;hfListen();};}""")
    page.locator('#edge-feedback button').click()
    page.wait_for_function("hf.on && !hf.muted && hf.state==='listening'")
    assert '直接说' in page.locator('#edge-feedback').inner_text()
    page.evaluate("""() => {
      sleepIris();window.testQuestion={id:101,foreground:true,image:'YWJj',hadCall:false};
      ensureConversation=()=>new Promise(r=>window.releaseConversation=r);
      window.asking=takeEdgeQuestion();
    }""")
    page.wait_for_function("edgeRequest?.id===101 && edgeRequest.preparing")
    page.evaluate("async()=>{sleepIris();window.releaseConversation();await window.asking;}")
    assert not page.evaluate('hf.on'), '取消后迟到结果不能开麦'
    assert page.locator('#edge-feedback').count()==0
    assert not errors,errors
    print('PASS 截图准备可见、失败保图、重试开麦、准备中取消')
    browser.close()
