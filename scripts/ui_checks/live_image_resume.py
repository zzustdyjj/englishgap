"""Local browser state-machine checks; no microphone or model calls."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser=p.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860},has_touch=True,is_mobile=True)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8796');page.wait_for_function("typeof liveVoice!=='undefined'&&state.status&&state.convId!=null")
    page.evaluate("""async()=>{
      state.convId=99998;state.awake=true;state.status.realtime=true;
      hf.on=true;hf.muted=false;hf.state='listening';state.sending=false;
      window.opens=0;window.liveReady=null;
      liveVoice.start=async()=>{window.opens++;await new Promise(r=>window.liveReady=r);liveVoiceEvent({type:'ready',semantic_turns:true});return true;};
      hc.refs=[new File(['fake'],'screenshot.jpg',{type:'image/jpeg'})];
      const started=await openLiveVoice(voiceIntent);
      if(started||window.opens!==0||!liveImagePending)throw new Error('pending image must stay in upload mode');
      state.sending=true;hc.refs=[];renderRefs();hfListen();
      if(window.opens!==0)throw new Error('do not reconnect before screenshot request finishes');
      state.sending=false;hf.state='capturing';await resumeLiveAfterImage();
      if(window.opens!==0)throw new Error('do not cut off a continuation recording');
      hfListen();
    }""")
    page.wait_for_function("window.opens===1&&typeof window.liveReady==='function'",timeout=5000)
    page.evaluate('hfListen();renderRefs()')
    assert page.evaluate('window.opens===1'), 'parallel callbacks must share one reconnect'
    page.evaluate('window.liveReady()');page.wait_for_function('!liveImageResume')
    assert page.evaluate("!liveImagePending&&!hf.connecting&&hf.semantic&&hf.on"), 'image completion restores semantic live mode'
    print('PASS image request waits for completion, preserves active recording, resumes live once')
    page.evaluate("""()=>{
      liveImagePending=true;hf.muted=true;hfListen();
    }""")
    assert page.evaluate('window.opens===1'), 'muting must prevent auto reconnect'
    page.evaluate('hf.muted=false;hfListen()');page.wait_for_function('window.opens===2')
    page.evaluate("hfStop();window.liveReady()");page.wait_for_function('!liveImageResume')
    assert page.evaluate('!hf.on&&!hf.connecting'), 'hangup during reconnect must not revive microphone'
    held=[]
    page.route('**/api/conversations/*/messages/stream',lambda route:held.append(route))
    page.evaluate("""()=>{
      state.awake=true;hf.on=true;hf.muted=false;hf.state='listening';state.sending=false;
      liveImagePending=true;hc.refs=[new File(['fake'],'test.jpg',{type:'image/jpeg'})];
      document.querySelector('#hc-input').value='What is this?';
      void homeSend();
    }""")
    page.wait_for_function('state.sending')
    page.wait_for_timeout(150)
    assert page.evaluate('window.opens===2'), 'real homeSend must not reconnect before image-text request finishes'
    assert len(held)==1
    held[0].fulfill(content_type='text/event-stream',body='data: {"type":"done","message":{"id":90031,"role":"assistant","text":"An apple.","markers":[]}}\n\n')
    page.wait_for_function('window.opens===3',timeout=5000)
    page.evaluate('window.liveReady()');page.wait_for_function('!liveImageResume')
    assert page.evaluate('!liveImagePending&&hf.on')
    print('PASS actual image-text submission waits, then automatically resumes without manual listen callback')
    assert not errors,errors
    print('PASS mute and hangup preserved during reconnect')
    browser.close()
