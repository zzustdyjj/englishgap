"""Local mock: realtime states and stale turns, without microphone/model calls."""
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860})
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8796')
    page.wait_for_function("typeof currentPage!=='undefined'&&currentPage==='home'")
    result=page.evaluate("""async()=>{
      state.awake=true;state.convId=12345;liveConv=12345;state.status.tts='server';
      Object.assign(hf,{on:true,state:'listening',muted:false});
      voiceVisual();const mode=()=>document.querySelector('#bar-live').dataset.voiceState;
      const modes=[mode()];
      liveVoiceEvent({type:'speech_start',turn:'a'});modes.push(mode());
      liveVoiceEvent({type:'speech_stop',turn:'a'});modes.push(mode());
      liveVoiceEvent({type:'speech_start',turn:'b'});
      liveVoiceEvent({type:'cancelled',turn:'a'});modes.push(mode());
      liveVoiceEvent({type:'discard',turn:'b'});modes.push(mode());
      liveVoiceError('test disconnected');modes.push(mode());
      return modes;
    }""")
    assert result==['waiting','capturing','processing','capturing','waiting','error'],result
    cleared=page.evaluate("""()=>{
      hf.error='';hf.on=true;state.awake=true;
      liveVoiceEvent({type:'speech_start',turn:'c'});
      liveVoiceEvent({type:'speech_stop',turn:'c'});
      hfStop();const stopped=!state.sending;
      hf.on=true;
      liveVoiceEvent({type:'speech_start',turn:'d'});
      liveVoiceEvent({type:'speech_stop',turn:'d'});
      ++speech.turn;
      liveVoiceEvent({type:'cancelled',turn:'d'});
      return stopped&&!state.sending;
    }""")
    assert cleared,'ending call or replay must release live busy state'
    held=page.evaluate("""()=>{
      stopPlayback(); const turn=++speech.turn;pcm.streaming=true;
      enqueueSpeech({url:'/should-not-play.wav'},turn);
      const result=!speech.playing&&speech.queue.length===1;
      stopPlayback();hf.on=false;return result;
    }""")
    assert held,'GAP audio must wait for streamed reply'
    assert not errors,errors
    print('PASS live states, late cancellation and explicit disconnection')
    browser.close()
