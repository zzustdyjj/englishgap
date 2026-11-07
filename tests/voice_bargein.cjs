// 用真实收音状态机和 PCM 帧复现插话，不打开麦克风或调用模型。
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('static/app.js', 'utf8');
const between = (a, b) => source.slice(source.indexOf(a), source.indexOf(b, source.indexOf(a)));
function setup(state = 'speaking', rate = 16000) {
  let now = 1000, stops = 0;
  const sent = [];
  const c = {Float32Array, Math, Date:{now:()=>now}, hc:{}, Iris:{level(){}},
    Listen:{playing:()=>false,pause(){}}, hfUpdateButton(){},
    stopPlayback(){stops++;}, downsample:x=>x, encodeWav:x=>x,
    sendVoice:x=>sent.push(x)};
  vm.createContext(c);
  vm.runInContext(between('const SILENCE_MS =', '// 免按键的状态显示'), c);
  vm.runInContext(between('function hfSetState(', 'async function hfStart('), c);
  vm.runInContext(between('const rmsOf =', '// ---------- 语音对话：AI 回复'), c);
  c.hf = vm.runInContext('hf', c);
  Object.assign(c.hf, {on:true, muted:false, state, rate});
  return {c, sent, stops:()=>stops, frame(ms, level, elapsed=ms) {
    now += elapsed;
    const data = new Float32Array(Math.round(rate * ms / 1000)).fill(level);
    c.hfFrame(data);
    return data;
  }};
}
const tests=[];
const test=(name,run)=>tests.push([name,run]);
test('打断用的前 300ms 属于同一句话，500ms 短句不被丢弃',()=>{
  const x=setup();
  for(let i=0;i<5;i++)x.frame(100,.10+i*.01);
  assert.equal(x.c.hf.state,'capturing');
  assert.equal(x.stops(),1);
  for(let i=0;i<12;i++)x.frame(100,0);
  assert.equal(x.sent.length,1,'第一次开口就应该发送，不要求再说一次');
  assert.ok(Math.abs(x.sent[0][0]-.10)<1e-6,'保留触发打断的第一个音');
});
test('等待模型期间的新一句话也能立即开始收音',()=>{
  const x=setup('waiting');x.frame(100,.08);
  assert.equal(x.c.hf.state,'waiting');assert.equal(x.stops(),0);
  for(let i=0;i<5;i++)x.frame(100,.08);
  for(let i=0;i<12;i++)x.frame(100,0);
  assert.equal(x.sent.length,1);
  assert.ok(Math.abs(x.sent[0][0]-.08)<1e-6,'等待确认时仍保留开口录音');
});
test('等待回答时短噪音不打断，也不把间隔噪音累加成插话',()=>{
  const x=setup('waiting');
  for(let burst=0;burst<5;burst++) {
    x.frame(100,.1);x.frame(100,0);
  }
  assert.equal(x.stops(),0);assert.equal(x.sent.length,0);
  assert.equal(x.c.hf.state,'waiting');
});
test('时长按 PCM 样本计算，后台成批到达的帧也不会丢句',()=>{
  const x=setup();
  for(let i=0;i<6;i++)x.frame(100,.1,0);
  for(let i=0;i<12;i++)x.frame(100,0,0);
  assert.equal(x.sent.length,1);
});
test('不同分帧大小的插话确认时长一致',()=>{
  for(const ms of [20,50,100,256]) {
    const x=setup();let elapsed=0;
    while(x.c.hf.state!=='capturing' && elapsed<1000){x.frame(ms,.1);elapsed+=ms;}
    assert.ok(elapsed>=200 && elapsed<=240+ms,`${ms}ms 帧在 ${elapsed}ms 才确认插话`);
  }
});
test('短噪音、静音、失焦和已经结束的通话不发送',()=>{
  const x=setup();x.frame(100,.2);
  for(let i=0;i<15;i++)x.frame(100,0);
  assert.equal(x.stops(),0);assert.equal(x.sent.length,0);
  for(const disabled of [{muted:true},{focusPaused:true},{on:false}]) {
    const x=setup('listening');Object.assign(x.c.hf,disabled);
    for(let i=0;i<10;i++)x.frame(100,.1);
    assert.equal(x.c.hf.state,'listening');assert.equal(x.sent.length,0);
  }
});
test('插话后，旧回复的结束通话暗号不能关闭麦克风',async()=>{
  let slept=false;
  const c={speech:{turn:1,muted:0},playbackIdle:()=>Promise.resolve(),sleepIris:()=>{slept=true;}};
  vm.createContext(c);
  vm.runInContext(between('function handleMarker(', '// Iris 当场标出的学习点'),c);
  c.handleMarker({kind:'confirm_end'},1);
  c.speech.muted=1; // 同一轮播放刚被插话取消，新一句尚未说完。
  await Promise.resolve();
  assert.equal(slept,false);
});
(async()=>{
  let failures=0;
  for(const [name,run] of tests)try{await run();console.log('PASS',name);}catch(e){failures++;console.error('FAIL',name,e.message);}
  if(failures)process.exitCode=1;
})();
