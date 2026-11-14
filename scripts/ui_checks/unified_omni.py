"""Local mock only: attachment composition, original replay and native SSE ownership."""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser=p.chromium.launch(channel='msedge')
    page=browser.new_page(viewport={'width':400,'height':860})
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8796')
    page.wait_for_function("typeof sendText==='function' && currentPage==='home'")
    page.evaluate("""()=>{
      state.status.unified_audio=true;state.awake=true;hf.on=true;hf.muted=false;
      liveVoice.pause=()=>{};liveVoice.resume=()=>{};
      window.requests=[];window.originalFetch=fetch;
      window.fetch=(url,opts)=>{requests.push(String(url));return originalFetch(url,opts)};
      addRefs([new File(['image'],'test.jpg',{type:'image/jpeg'})]);
    }""")
    assert page.evaluate("hf.muted&&hc.pausedHf&&document.body.classList.contains('composing')")
    page.evaluate("hfFrame(new Float32Array(1024))")
    assert not page.evaluate("requests.some(x=>x.includes('/voice/stream'))")
    page.evaluate("startDictation()")
    assert page.evaluate('hc.rec&&hc.viaHf&&hf.muted')
    page.evaluate("stopDictation(false);document.querySelector('#hc-refs button').click()")
    assert page.evaluate('!hf.muted&&!hc.pausedHf')
    page.evaluate("hf.muted=true;addRefs([new File(['image'],'test.jpg')]);document.querySelector('#hc-refs button').click()")
    assert page.evaluate('hf.muted&&!hc.pausedHf'), 'already-muted call must stay muted'
    page.evaluate("""()=>{
      window.replayed=[];replayMessage=async m=>replayed.push(m.audio_url);
      const m={id:99001,role:'assistant',text:'Original',audio_url:'/uploads/native.wav'};
      const el=buildMessage(m,{spoken:true});document.querySelector('#messages').append(el);showMessageTools(el);
    }""")
    page.evaluate("messageTools.readButton.click()")
    assert page.evaluate("replayed[0]==='/uploads/native.wav'")
    page.evaluate("""()=>{
      const el=buildMessage({id:99002,role:'assistant',text:'No audio'});document.querySelector('#messages').append(el);showMessageTools(el);messageTools.readButton.click();
    }""")
    assert page.evaluate('replayed.length===1')
    assert not page.evaluate("requests.some(x=>x.includes('/tts'))")
    page.evaluate("""async()=>{
      state.awake=true;hf.on=true;hf.muted=false;hc.pausedHf=false;
      addRefs([new File(['image'],'test.jpg')]);hc.dictated=true;document.querySelector('#hc-input').value='What is this?';
      window.played=[];playPcm=(data,rate,turn)=>played.push(turn);
      window.submitFetch=fetch;
      window.fetch=async(url,opts)=>{
        if(!String(url).includes('/messages/stream'))return submitFetch(url,opts);
        window.sentAudio=opts.body.has('audio');window.sentImages=opts.body.getAll('images').length;
        const events=[{type:'user',message:{id:99003,role:'user',text:'What is this?'}},{type:'native_audio'},
          {type:'delta',text:'It is red.'},{type:'pcm',data:'AAAA',rate:24000},
          {type:'done',message:{id:99004,role:'assistant',text:'It is red.',audio_url:'/uploads/new.wav'}},
          {type:'learning_note',message:{id:99004,revision:0,role:'assistant',text:'It is red.\\n\\n拓展：A red apple.',audio_url:'/uploads/new.wav',markers:[{kind:'gap',category:'单词',text:'red',candidate:true}]}}];
        return new Response(events.map(e=>'data: '+JSON.stringify(e)+'\\n\\n').join(''),{status:200});
      };
      await homeSend();await Promise.resolve();
    }""")
    assert page.evaluate('!sentAudio&&sentImages===1&&played.length===1')
    assert page.evaluate('!state.sending&&!hf.muted&&!hc.pausedHf')
    assert page.evaluate("document.querySelector('.vs-line.ai[data-message-id=\"99004\"]').dataset.audioUrl==='/uploads/new.wav'")
    assert page.evaluate("document.querySelector('.vs-line.ai[data-message-id=\"99004\"]').closest('.vs-turn').querySelector('.gap-chip .gc-text')?.textContent==='red'"), 'HTTP note must update its own header as well as body'
    page.evaluate("""()=>{
      window.beforePlayed=played.length;
      window.fetch=async(url,opts)=>{
        if(!String(url).includes('/messages/stream'))return submitFetch(url,opts);
        await new Promise(resolve=>window.releaseResponse=resolve);
        return new Response([{type:'native_audio'},{type:'pcm',data:'AAAA',rate:24000},
          {type:'delta',text:'Late'},{type:'done',message:{id:99005,role:'assistant',text:'Late',audio_url:'/uploads/late.wav'}}]
          .map(e=>'data: '+JSON.stringify(e)+'\\n\\n').join(''));
      };
      window.pendingSend=sendText('late answer',null,null,{spoken:true});
    }""")
    page.wait_for_function("typeof releaseResponse==='function'")
    page.evaluate("openComposer({focus:false});releaseResponse()")
    page.evaluate('pendingSend')
    assert page.evaluate('played.length===beforePlayed&&hf.muted'), 'late native event must not reclaim playback'
    page.evaluate("""()=>{
      closeComposer();window.rejectResponse=null;
      window.fetch=async(url,opts)=>{
        if(!String(url).includes('/messages/stream'))return submitFetch(url,opts);
        await new Promise((resolve,reject)=>window.rejectResponse=reject);
      };
      window.failedSend=sendText('failed request',null,null,{spoken:true});
    }""")
    page.wait_for_function("typeof rejectResponse==='function'")
    page.evaluate("openComposer({focus:false});rejectResponse(new Error('test failure'))")
    page.evaluate('failedSend')
    assert page.evaluate("hf.muted&&document.body.classList.contains('composing')"), 'failure must not unmute editor'
    assert not errors, errors
    browser.close()
    print('PASS image editing and dictation; mute restoration; original replay; native SSE without TTS')
