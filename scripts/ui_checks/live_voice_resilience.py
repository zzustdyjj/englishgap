"""Local mock only: real DOM and player ownership, no microphone/model requests."""
import os
from playwright.sync_api import sync_playwright

BASE=os.environ.get('BASE','http://127.0.0.1:8796')
if not BASE.startswith(('http://127.0.0.1:', 'http://localhost:')):
    raise SystemExit('Only localhost mock is allowed')

with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',args=['--autoplay-policy=no-user-gesture-required'])
    page=browser.new_page(viewport={'width':400,'height':860},has_touch=True,is_mobile=True)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(BASE);page.wait_for_function("typeof liveVoice !== 'undefined' && currentPage==='home'")
    page.evaluate("""() => {
      state.convId=99998;liveConv=99998;state.awake=true;hf.on=true;hf.muted=false;
      liveVoiceEvent({type:'speech_start',turn:'native-subtitles'});
      liveVoiceEvent({type:'responding',turn:'native-subtitles'});
      liveVoiceEvent({type:'reply_delta',turn:'native-subtitles',text:'Hello'});
      liveVoiceEvent({type:'reply_delta',turn:'native-subtitles',text:' there.'});
    }""")
    assert page.evaluate("liveTurns.get('native-subtitles').reply==='Hello there.'"), '原生音频字幕增量不能插入换行或触发设备TTS'
    page.evaluate("liveVoiceEvent({type:'cancelled',turn:'native-subtitles',input_pending:false});liveVoiceEvent({type:'reply_delta',turn:'native-subtitles',text:'STALE'})")
    assert page.evaluate("!liveTurns.get('native-subtitles').reply.includes('STALE')"), '取消后迟到字幕不应出现'
    print('PASS native audio subtitles and cancellation')
    page.evaluate("""() => {
      state.convId=99998;liveConv=99998;state.awake=true;hf.on=true;hf.muted=false;
      liveVoiceEvent({type:'speech_start',turn:'merged'});
      liveVoiceEvent({type:'speech_stop',turn:'merged'});
      liveVoiceEvent({type:'input_preview',turn:'merged',text:'Many people were enjoying.'});
      window.beforeResumeCount=document.querySelectorAll('.vs-turn').length;
      liveVoiceEvent({type:'speech_resume',turn:'merged'});
      liveVoiceEvent({type:'input_preview',turn:'merged',text:'Many people were enjoying the fresh air.'});
    }""")
    assert page.evaluate("document.querySelectorAll('.vs-turn').length===window.beforeResumeCount && hf.state==='capturing'"), '续说不应创建第二条字幕或停止收听'
    assert page.evaluate("liveTurns.get('merged').homeTurn.textContent.includes('enjoying the fresh air') && !liveTurns.get('merged').user"), '合并预览在保存前不能伪装为已保存消息'
    page.evaluate("""() => {
      window.intentAcks=[];liveVoice.intentAcknowledge=x=>intentAcks.push(x);
      liveVoiceEvent({type:'speech_start',turn:'intent',revision:1});
      liveVoiceEvent({type:'speech_stop',turn:'intent',revision:1});
      liveVoiceEvent({type:'intent_state',turn:'intent',revision:1,status:'waiting',detail:'我还在听'});
    }""")
    assert page.evaluate("hf.state==='continuing' && !state.sending"), '语义等待不能显示忙碌'
    page.evaluate("""() => {
      liveVoiceEvent({type:'speech_resume',turn:'intent',revision:2});
      liveVoiceEvent({type:'intent_admit',turn:'intent',revision:1});
      liveVoiceEvent({type:'intent_state',turn:'intent',revision:1,status:'preparing'});
    }""")
    assert page.evaluate("hf.state==='capturing' && intentAcks.at(-1).allowed===false"), '续说拒绝旧回答，旧状态不能覆盖收听'
    page.evaluate("""() => {
      liveVoiceEvent({type:'speech_stop',turn:'intent',revision:2});
      liveVoiceEvent({type:'intent_state',turn:'intent',revision:2,status:'preparing'});
      liveVoiceEvent({type:'intent_admit',turn:'intent',revision:2});
    }""")
    assert page.evaluate("intentAcks.at(-1).allowed===true"), '当前完整输入允许回答'
    print('PASS intent waiting, stale admission refusal and current revision admission')
    page.evaluate("""() => {
      state.convId=99998;liveConv=99998;state.awake=true;hf.on=true;hf.muted=false;
      hf.lastFrameAt=Date.now();state.status.tts='server';
      liveVoiceEvent({type:'speech_start',turn:'one'});
      liveVoiceEvent({type:'speech_stop',turn:'one'});
      liveVoiceEvent({type:'cancelled',turn:'one'});
      window.cancelledCaptionKept=liveTurns.get('one').homeTurn.isConnected&&!liveTurns.get('one').homeTurn.hidden;
      liveVoiceEvent({type:'speech_start',turn:'two'});
      liveVoiceEvent({type:'transcript',turn:'one',text:'First actual utterance',
        user:{id:90001,role:'user',text:'First actual utterance',markers:[]}});
    }""")
    assert page.evaluate("liveTurns.get('one').userEl.isConnected"), '迟到的真实转写不能丢在已删除节点上'
    assert page.evaluate("window.cancelledCaptionKept"), '取消回答时等待转写的输入字幕不能被隐藏'
    assert page.evaluate("liveTurns.get('one').homeTurn.querySelector('[data-message-id=\"90001\"]')!==null"), '取消后的真实输入仍要绑定消息'
    assert page.evaluate("hf.state==='capturing' && !state.sending"), '旧转写不能重置新输入'
    assert page.evaluate("!liveTurns.get('one').homeTurn.textContent.includes('已打断')"), '打断后不留已打断提示'
    page.evaluate("""() => {
      liveVoiceEvent({type:'speech_start',turn:'late-recovery'});
      liveVoiceEvent({type:'reconnecting'});
      liveVoiceEvent({type:'transcript',turn:'late-recovery',text:'Saved input',user:{id:90003,role:'user',text:'Saved input',markers:[]}});
    }""")
    assert page.evaluate("liveTurns.get('late-recovery').homeTurn.isConnected && !liveTurns.get('late-recovery').homeTurn.hidden"), '迟到转写要恢复首页字幕，不只恢复历史列表'
    page.evaluate("""() => {
      liveVoiceEvent({type:'speech_start',turn:'discarded-pending-save'});
      liveVoiceEvent({type:'discard',turn:'discarded-pending-save'});
      liveVoiceEvent({type:'speech_start',turn:'active-after-discard'});
      liveVoiceEvent({type:'transcript',turn:'discarded-pending-save',text:'Saved later',user:{id:90004,role:'user',text:'Saved later',markers:[]}});
    }""")
    assert page.evaluate("document.querySelectorAll('#vs-ai').length===1 && document.querySelector('#vs-ai').closest('.vs-turn')===liveTurns.get('active-after-discard').homeTurn"), '恢复旧字幕不能抢占当前轮次的DOM id'
    page.evaluate("""() => {
      liveVoiceEvent({type:'ready',reconnected:true,audio_control:true});
      liveVoiceEvent({type:'speech_start',turn:'two'});
    }""")
    page.evaluate("liveVoiceEvent({type:'speech_stop',turn:'two'});liveVoiceEvent({type:'continuation_wait',turn:'two'});")
    assert page.evaluate("hf.state==='continuing'"), '额外等候应与处理状态区分'
    page.evaluate("liveVoiceEvent({type:'responding',turn:'two'})")
    assert page.evaluate("hf.state==='waiting' && state.sending")
    page.evaluate("liveVoiceEvent({type:'turn_error',turn:'two',detail:'识别暂时失败，可以继续说'})")
    assert page.evaluate("hf.on && !state.sending && hf.state==='listening'"), '单句失败不能挂断通话'
    page.evaluate("hf.muted=true;liveVoiceEvent({type:'reconnecting'});")
    assert page.evaluate("hf.on && hf.connecting && hf.muted"), '重连仍保持麦克风所属通话和静音意图'
    page.evaluate("liveVoiceEvent({type:'ready',reconnected:true,audio_control:true})")
    assert page.evaluate("hf.on && !hf.connecting && hf.muted")
    page.evaluate("""() => {
      hf.muted=false;liveVoiceEvent({type:'speech_start',turn:'thinking'});
      liveVoiceEvent({type:'transcript',turn:'thinking',text:'让我想一下',user:{id:90002,role:'user',text:'让我想一下',markers:[]}});
      liveVoiceEvent({type:'holding',turn:'thinking'});
    }""")
    assert page.evaluate("hf.on && !state.sending && hf.state==='listening' && liveTurns.get('thinking').userEl.isConnected"), '主动思考时保持收听，保留输入，不留处理占位'
    print('PASS cancelled late transcript, continuation states, recoverable failure and reconnect mute')

    page.evaluate("""() => {
      hf.muted=false;liveVoiceEvent({type:'speech_start',turn:'old-plan'});
      stopPlayback(); // local barge-in confirmed; provider speech_started is still in flight
      liveVoiceEvent({type:'tutor_step',turn:'old-plan',plan_id:'stale',step_id:'0',revision:0,kind:'wait'});
    }""")
    assert page.evaluate("!liveTurns.get('old-plan').planActive"), '本机已打断后，迟到的工具步骤不能复活'

    result=page.evaluate("""() => {
      liveVoiceEvent({type:'speech_start',turn:'error-audio'});
      liveVoiceEvent({type:'speech_stop',turn:'error-audio'});
      liveVoiceEvent({type:'pcm',turn:'error-audio',rate:24000,data:btoa(String.fromCharCode(1,0).repeat(24000))});
      const before=pcm.sources.size;
      liveVoiceEvent({type:'turn_error',turn:'error-audio',detail:'Interrupted'});
      return {before,after:pcm.sources.size,playing:speech.playing};
    }""")
    assert result['before']>0 and result['after']==0 and not result['playing'], ('error left scheduled audio alive',result)

    result=page.evaluate("""() => {
      stopPlayback();const turn=++speech.turn;hf.on=false;
      const played=[];const original=player.play;
      player.play=()=>{played.push(player.src);return Promise.resolve()};
      enqueueSpeech({url:'/audio/first.wav'},turn);const ended=player.onended;
      enqueueSpeech({url:'/audio/second.wav'},turn);
      ended();ended();
      const stillSecond=speech.playing;
      // A PCM chunk cannot play on top of an active file.
      playPcm(btoa(String.fromCharCode(1,0).repeat(2400)),24000,turn);
      const sources=pcm.sources.size;
      stopPlayback();player.play=original;
      return {stillSecond,sources,played:played.length};
    }""")
    assert result['stillSecond'] and result['played']==2, ('duplicate ended advanced a newer item',result)
    assert result['sources']==0, ('PCM overlapped file playback',result)

    pauses=page.evaluate("""async () => {
      stopPlayback();const play=player.play,pause=player.pause;let rejectOld,pauses=0;
      player.pause=()=>{pauses++};player.src='/audio/old.wav';
      player.play=()=>new Promise((resolve,reject)=>{rejectOld=reject});
      enqueueSpeech({url:'/audio/old.wav',start:0,end:1},++speech.turn);
      stopPlayback();player.play=()=>Promise.resolve();
      enqueueSpeech({url:'/audio/new.wav'},++speech.turn);pauses=0;
      rejectOld(new Error('old play failed'));await Promise.resolve();await Promise.resolve();
      const count=pauses;stopPlayback();player.play=play;player.pause=pause;return count;
    }""")
    assert pauses==0, '旧片段迟到的 play rejection 不得暂停新一轮'
    page.route('**/api/messages/90009/trash',lambda route:route.fulfill(status=200,content_type='application/json',body='{}'))
    page.evaluate("""() => {
      state.convId=99998;liveConv=99998;state.awake=true;hf.on=true;hf.muted=false;
      liveVoice.messageDeleted=id=>{window.deletedVoiceId=id;return true};
      liveVoiceEvent({type:'speech_start',turn:'trash-draft',revision:1});
      liveVoiceEvent({type:'speech_stop',turn:'trash-draft',revision:1});
      liveVoiceEvent({type:'input_preview',turn:'trash-draft',revision:1,text:'I was going to'});
      liveVoiceEvent({type:'input_saved',turn:'trash-draft',revision:1,text:'I was going to',
        user:{id:90009,role:'user',text:'I was going to',kind:'incomplete',markers:[]}});
      liveTurns.get('trash-draft').homeTurn.scrollIntoView({block:'center'});
    }""")
    assert page.evaluate("liveTurns.get('trash-draft').userEl.dataset.messageId==='90009'"), '保存草稿后文字页也要绑定消息编号'
    page.wait_for_timeout(300)
    page.locator('#vs-captions [data-message-id="90009"]').click()
    page.get_by_role('button',name='更多',exact=True).click()
    delete=page.get_by_role('button',name='移入垃圾箱',exact=True)
    assert delete.is_enabled(), '等待/处理中也应允许删除已保存语音'
    delete.click()
    page.wait_for_function("window.deletedVoiceId===90009")
    page.evaluate("""() => {
      liveVoiceEvent({type:'transcript',turn:'trash-draft',revision:1,text:'late transcript',
        user:{id:90009,role:'user',text:'late transcript',markers:[]}});
      liveVoiceEvent({type:'sentence',turn:'trash-draft',revision:1,text:'late reply'});
    }""")
    assert page.locator('[data-message-id="90009"]').count()==0, '迟到转写不能复活已删除语音'
    assert page.evaluate("liveTurns.get('trash-draft').deleted && !state.sending"), '删除后必须释放等待状态'
    print('PASS saved voice draft trash, busy-state deletion and late-event suppression')
    page.evaluate("""() => {
      state.convId=99998;liveConv=99998;hf.on=true;hf.muted=false;
      liveVoiceEvent({type:'speech_start',turn:'note-old'});
      const user={id:90020,role:'user',text:'freezing?',markers:[],revision:0};
      const assistant={id:90021,role:'assistant',text:'It means very cold.',markers:[],audio_url:'/uploads/native.wav',revision:0};
      liveVoiceEvent({type:'done',turn:'note-old',user,assistant});
      liveVoiceEvent({type:'speech_start',turn:'note-next'});
      window.noteSpeech=speech.turn;window.noteState=hf.state;
      window.noteEvent={type:'learning_note',turn:'note-old',assistant:{...assistant,
        text:'It means very cold.\\n\\n拓展：\\nFrozen means already frozen.',
        markers:[{kind:'gap',category:'单词',text:'freezing',candidate:true}]}};
      liveVoiceEvent(window.noteEvent);
    }""")
    assert page.evaluate("liveTurns.get('note-old').homeTurn.querySelector('.gap-chip').textContent.includes('freezing')")
    assert page.evaluate("liveTurns.get('note-old').homeTurn.querySelector('details.extra') && !liveTurns.get('note-old').homeTurn.querySelector('details.extra').open")
    assert page.evaluate("speech.turn===window.noteSpeech&&hf.state===window.noteState&&!liveTurns.get('note-next').homeTurn.textContent.includes('freezing')"), '后台补充不影响下一轮/播放'
    page.route('**/api/messages/90020/rewrite',lambda route:route.fulfill(json=(
        {'user':{'id':90020,'role':'user','text':'new question','revision':1},
         'assistant':{'id':90021,'role':'assistant','text':'new answer','markers':[],'revision':1}}
        if route.request.method=='POST' else {'id':90020,'role':'user','text':'freezing?','revision':0})))
    page.evaluate("state.sending=false;rewriteMessage(90020,liveTurns.get('note-old').homeTurn.querySelector('.vs-line.you'))")
    page.get_by_label('修改后的问题').fill('new question')
    page.get_by_role('button',name='发送',exact=True).click()
    page.wait_for_function("!state.sending && !activeRewrite")
    page.evaluate("liveVoiceEvent({...window.noteEvent,assistant:{...window.noteEvent.assistant,text:'STALE NOTE'}})")
    assert page.evaluate("!liveTurns.get('note-old').homeTurn.textContent.includes('STALE NOTE')"), '重写后迟到补充不能覆盖'
    print('PASS late learning notes, collapsed expansion, next-turn isolation and rewrite revision')
    assert not errors,errors
    print('PASS playback callback ownership and PCM/file exclusion')
    browser.close()
