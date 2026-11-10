"""Local browser execution checks. No microphone or model calls."""
from playwright.sync_api import sync_playwright
import os
base=os.environ.get('BASE','http://127.0.0.1:8796')
if not base.startswith(('http://127.0.0.1:','http://localhost:')):raise SystemExit('Local only')
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860})
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(base);page.wait_for_function('state.status !== null && typeof tutorPlayer !== "undefined"')
    result=page.evaluate('''()=>{
      state.awake=true;hf.on=false;stopPlayback();++speech.turn;
      const acks=[];liveVoice.acknowledge=e=>acks.push(e);
      player.play=()=>Promise.resolve();
      const command={plan_id:'p',revision:0,step_id:'0',kind:'replay',url:'/api/tutor/audio/mock',rate:.75};
      tutorPlayer.receive(command);
      const before=acks.length===0 && player.playbackRate===.75 && player.preservesPitch;
      player.onended();const after=acks.length===1 && acks[0].status==='ended';
      tutorPlayer.receive({...command,step_id:'1'});const late=player.onended;
      stopPlayback();++speech.turn;
      enqueueSpeech({url:'/new.wav'},speech.turn);
      late();const newStillPlaying=speech.playing;
      stopPlayback();
      const cursors=[];liveVoice.playback=e=>cursors.push(e);
      tutorPlayer.receive({...command,plan_id:'crop',sentence_id:'s',start_ms:3000,duration_ms:1000});
      player.currentTime=.1;player.ontimeupdate();
      const absoluteCursor=cursors.at(-1)?.offset_ms===3100 && !cursors.at(-1)?.ended;
      stopPlayback();return {before,after,newStillPlaying,absoluteCursor};
    }''')
    assert result=={'before':True,'after':True,'newStillPlaying':True,'absoluteCursor':True},result
    assert not errors,errors
    browser.close()
print('PASS controls honor actual ended, preserve pitch and reject stale player callbacks')
