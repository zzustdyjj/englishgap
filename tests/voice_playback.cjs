// 执行真实播放函数，用可控的音频完成回调复现竞态，不访问模型或真实麦克风。
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const app = fs.readFileSync('static/app.js', 'utf8');
const between = (a, b) => app.slice(app.indexOf(a), app.indexOf(b, app.indexOf(a)));
const tick = () => new Promise(resolve => setImmediate(resolve));
function setup() {
  const log = [], sources = [], timers = new Map(), listeners = new Map();
  let timer = 0;
  const player = {src:'', currentTime:0, paused:true, playbackRate:1,
    play(){this.paused=false;log.push('file:'+this.src);return Promise.resolve();}, pause(){this.paused=true;},
    addEventListener(k,fn){listeners.set(k,fn);},removeEventListener(k,fn){if(listeners.get(k)===fn)listeners.delete(k);}};
  class Ctx {
    constructor(){this.state='running';this.currentTime=0;this.destination={};}
    createAnalyser(){return {connect(){},getFloatTimeDomainData(){}};}
    createBuffer(_,n,rate){return {duration:n/rate,getChannelData:()=>new Float32Array(n)};}
    createBufferSource(){const s={connect(){},start(){log.push('pcm');},stop(){},disconnect(){}};sources.push(s);return s;}
    suspend(){this.state='suspended';return Promise.resolve();} resume(){this.state='running';return Promise.resolve();}
  }
  const c={window:{AudioContext:Ctx},AudioContext:Ctx,Float32Array,atob,AbortController,console,player,
    setTimeout(fn){timers.set(++timer,fn);return timer;},clearTimeout(id){timers.delete(id);},
    hf:{on:true,muted:false,state:'listening'},state:{awake:true,status:{tts:'server'}},
    hfSetState(s){c.hf.state=s;},hfListen(){c.hf.state='listening';},voiceVisual(){},
    pauseMic(){c.hf.muted=true;},Listen:{resume(){},close(){},playing:()=>false,pause(){}},
    toast:t=>log.push('notice:'+t),api:async()=>({audio_url:'gap.wav'}),
    stripMarkdown:t=>t,splitExtra:t=>[t],unlockAudio(){},jsonBody:()=>({}),fetch:async()=>({ok:true})};
  vm.createContext(c);
  vm.runInContext(between('const speech = {','// ---------- 语音对话：发送一轮'),c);
  vm.runInContext(between('async function playGapAudio(', 'function openGapDetail('),c);
  c.speech=vm.runInContext('speech',c);c.pcm=vm.runInContext('pcm',c);
  return {c,log,sources,player,timers,listeners,pcm:()=>c.playPcm('AQACAA==',24000,1)};
}
const cases=[];const test=(n,f)=>cases.push([n,f]);
test('继续精听等本轮所有朗读和原声结束',async()=>{
  const x=setup(),{c}=x;c.speech.turn=1;c.pcm.streaming=true;
  c.Listen.resume=()=>x.log.push('listen');
  c.enqueueSpeech({resume:true,ordered:true},1);x.pcm();
  c.enqueueSpeech({url:'gap.wav',ordered:true},1);
  assert.deepEqual(x.log,['pcm']);
  x.sources[0].onended();assert.deepEqual(x.log,['pcm','file:gap.wav']);
  x.player.onended();assert.ok(!x.log.includes('listen'));
  c.pcm.streaming=false;c.checkIdle();assert.equal(x.log.at(-1),'listen');
});
test('系统暂停导致的迟到 play 拒绝不丢掉恢复中的文件',async()=>{
  const x=setup(),{c}=x;c.speech.turn=1;let reject;
  x.player.play=()=>new Promise((_,r)=>reject=r);
  c.enqueueSpeech({url:'gap.wav',ordered:true},1);const oldReject=reject;
  c.handleAudioFocus('focus_transient');c.handleAudioFocus('focus_gain');
  oldReject(Object.assign(new Error('paused'),{name:'AbortError'}));await tick();
  assert.ok(c.speech.current);assert.equal(c.speech.playing,true);assert.equal(x.log.length,0);
});
test('设备朗读恢复后仍在说话时，兜底定时器不能放行原声',()=>{
  const x=setup(),{c}=x;c.speech.turn=1;
  const synth={speaking:false,paused:false,speak(){this.speaking=true;},pause(){this.paused=true;},resume(){this.paused=false;},cancel(){this.speaking=false;}};
  c.window.speechSynthesis=c.speechSynthesis=synth;c.SpeechSynthesisUtterance=function(t){this.text=t;};
  c.enqueueSpeech({text:'a long answer'},1);c.enqueueSpeech({url:'gap.wav',ordered:true},1);
  c.handleAudioFocus('focus_transient');c.handleAudioFocus('focus_gain');
  for(const fn of [...x.timers.values()])fn();
  assert.equal(synth.speaking,true);assert.equal(x.log.length,0);
});
test('没有缓存音频时重播也不朗读拓展',()=>{
  const x=setup(),{c}=x;let spoken;
  c.splitExtra=()=>['正文','拓展'];c.window.speechSynthesis=c.speechSynthesis={speak(u){spoken=u.text;},cancel(){}};
  c.SpeechSynthesisUtterance=function(t){this.text=t;};
  c.replayMessage({text:'正文和拓展'});assert.equal(spoken,'正文');
});
test('重播纳入通话播放状态，播完恢复收听，手动暂停不能被取消',async()=>{
  const x=setup(),{c}=x;
  const work=c.replayMessage({audio_url:'cached.wav',text:'hello'});
  assert.equal(c.speech.playing,true);assert.equal(c.hf.state,'speaking');
  x.player.onended();await work;
  assert.equal(c.hf.state,'listening');assert.equal(c.hf.muted,false);
  const paused=c.replayMessage({audio_url:'cached.wav'});
  c.hf.muted=true;x.player.onended();await paused;
  assert.equal(c.hf.muted,true);
});
test('GAP 原声排在前一句 PCM 后，后一句 PCM 等原声结束',async()=>{
  const x=setup(),{c}=x;c.speech.turn=1;c.pcm.streaming=true;x.pcm();
  let resolve;c.api=()=>new Promise(r=>resolve=r);
  const pending=c.playGapAudio(7,1,true);x.pcm();
  assert.deepEqual(x.log,['pcm'],'慢卡片请求期间不能抢播后一句');
  resolve({audio_url:'gap.wav'});await pending;
  assert.deepEqual(x.log,['pcm'],'原声必须等前一句结束');
  x.sources[0].onended();assert.deepEqual(x.log,['pcm','file:gap.wav']);
  x.player.onended();assert.deepEqual(x.log,['pcm','file:gap.wav','pcm']);
});
test('旧版播放暗号也不能与 PCM 混音',async()=>{
  const x=setup(),{c}=x;c.speech.turn=1;c.pcm.streaming=true;x.pcm();
  await c.playGapAudio(7,1);assert.deepEqual(x.log,['pcm']);
  x.sources[0].onended();assert.deepEqual(x.log,['pcm']);
  c.pcm.streaming=false;c.checkIdle();assert.deepEqual(x.log,['pcm','file:gap.wav']);
});
test('取消后迟到的卡片结果不播放',async()=>{
  const x=setup(),{c}=x;c.speech.turn=1;let resolve;c.api=()=>new Promise(r=>resolve=r);
  const pending=c.playGapAudio(7,1,true);c.stopPlayback();resolve({audio_url:'gap.wav'});await pending;
  assert.equal(x.log.length,0);assert.equal(c.speech.queue.length,0);
});
test('取消移除 metadata 监听，旧完成事件不推进新队列',()=>{
  const x=setup(),{c}=x;c.speech.turn=1;c.enqueueSpeech({url:'clip.wav',start:1,end:2,ordered:true},1);
  const old=x.listeners.get('loadedmetadata');c.stopPlayback();c.speech.turn=2;c.enqueueSpeech({url:'new.wav'},2);
  const n=x.log.length;old?.();assert.equal(x.log.length,n);assert.equal(x.player.src,'new.wav');
  assert.equal(x.listeners.has('loadedmetadata'),false);
});
test('临时失焦暂停播放，恢复后继续；主动静音保持',async()=>{
  const x=setup(),{c}=x;c.speech.turn=1;c.enqueueSpeech({url:'gap.wav',ordered:true},1);
  assert.equal(typeof c.handleAudioFocus,'function');
  c.handleAudioFocus('focus_transient');assert.equal(x.player.paused,true);assert.equal(c.hf.focusPaused,true);
  c.hf.muted=true;c.handleAudioFocus('focus_gain');await tick();
  assert.equal(x.player.paused,false);assert.equal(c.hf.muted,true);assert.equal(c.hf.focusPaused,false);
});
test('失焦期间到达的 PCM 不播放；通话结束后迟到恢复不播放',()=>{
  const x=setup(),{c}=x;c.speech.turn=1;
  assert.equal(typeof c.handleAudioFocus,'function');
  c.handleAudioFocus('focus_transient');x.pcm();assert.equal(x.sources.length,0);
  c.stopPlayback();c.hf.on=false;c.handleAudioFocus('focus_gain');assert.equal(x.sources.length,0);
});
test('朗读收到部分声音后报错，要提示而不是静默成功',async()=>{
  const x=setup(),{c}=x;
  vm.runInContext(between('let reading = null;', '// ---------- 对话：流式发送'),c);
  c.readEvents=async(_,emit)=>{emit({type:'pcm',data:'AQACAA==',rate:24000});emit({type:'error',detail:'test failure'});};
  const work=c.readAloud('hello');await tick();x.sources.forEach(s=>s.onended?.());await work;
  assert.ok(x.log.some(s=>s.startsWith('notice:')&&/中断|失败/.test(s)),'中途错误不能被吞掉');
});
test('有 PCM 但流没有 done 就结束，也要提示中断',async()=>{
  const x=setup(),{c}=x;vm.runInContext(between('let reading = null;', '// ---------- 对话：流式发送'),c);
  c.readEvents=async(_,emit)=>emit({type:'pcm',data:'AQACAA==',rate:24000});
  const work=c.readAloud('hello');await tick();x.sources.forEach(s=>s.onended?.());await work;
  assert.ok(x.log.some(s=>s.startsWith('notice:')));
});
(async()=>{let failures=0;for(const [n,f] of cases){try{await f();console.log('PASS '+n);}catch(e){failures++;console.error('FAIL '+n+'\n'+e.message);}}if(failures)process.exitCode=1;})();
