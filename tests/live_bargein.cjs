const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('static/app.js','utf8');
const between=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
function setup(){
  const sent=[];let stopped=0;
  const c={Float32Array,Math,Date,hc:{refs:[]},hf:{on:true,muted:false,rate:16000,floor:.002,state:'speaking',preroll:[],loud:0},
    speech:{playing:true},pcm:{sources:new Set()},Listen:{playing:()=>false,pause(){}},Iris:{level(){}},
    liveVoice:{active:true,ready:true},liveFrame:data=>sent.push(data),hfListen(){throw Error('unexpected fallback')},
    stopPlayback(){stopped++;c.speech.playing=false;}};
  vm.createContext(c);vm.runInContext(between('const rmsOf =','function hfCapture('),c);
  vm.runInContext(between('function hfFrame(','// ---------- 语音对话：AI 回复'),c);
  return {c,sent,stops:()=>stopped,frame(ms,level){c.hfFrame(new Float32Array(ms*16).fill(level));}};
}
for(const ms of [20,50,100,256]){
  const x=setup();let elapsed=0;
  while(!x.stops()){x.frame(ms,.03);elapsed+=ms;assert(elapsed<500);}
  assert(elapsed>=180 && elapsed<180+ms+1);
  assert(x.sent.some(frame=>Math.abs(frame[0]-.03)<1e-6),'confirmed onset retained');
  x.frame(100,.025);assert(Math.abs(x.sent.at(-1)[0]-.025)<1e-6,'next syllable immediately forwarded');
}
const noise=setup();for(let i=0;i<5;i++){noise.frame(100,.1);noise.frame(100,0);}
assert.equal(noise.stops(),0);assert(noise.sent.every(frame=>frame.every(value=>value===0)));
const reconnect=setup();reconnect.c.liveVoice.ready=false;reconnect.frame(100,.1);
assert.equal(reconnect.sent.length,0);assert.equal(reconnect.stops(),0);
console.log('PASS realtime onset retention, quieter barge-in, burst-noise rejection and reconnect isolation');

const semantic=setup();semantic.c.hf.semantic=true;
semantic.c.liveAudible=()=>true;
const playback=[];semantic.c.livePlaybackState=playing=>playback.push(playing);
for(const level of [.001,.02,.1,0])semantic.frame(256,level);
assert.equal(semantic.stops(),0,'amplitude alone cannot cancel semantic playback');
assert.equal(semantic.sent.length,4,'all audio including first phoneme must reach semantic detection');
assert(Math.abs(semantic.sent[2][0]-.1)<1e-6,'do not replace uncertain audio with zeros');
assert(playback.every(Boolean));
console.log('PASS semantic mode forwards audio without locally stopping playback');
