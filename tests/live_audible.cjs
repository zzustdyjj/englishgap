const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const src=fs.readFileSync('static/app.js','utf8');
const c={Date,hf:{},Listen:{playing:()=>false,pos:()=>0},player:{paused:false,ended:false,readyState:1},
  window:{speechSynthesis:{speaking:false,paused:false}},pcm:{ctx:{state:'running',currentTime:1},sources:new Set()}};
vm.createContext(c);vm.runInContext(src.slice(src.indexOf('function liveAudible('),src.indexOf('function livePlaybackState(')),c);
assert.equal(c.liveAudible(),false,'loading HTML audio is not audible');
c.player.readyState=3;assert.equal(c.liveAudible(),true);
c.player.paused=true;c.pcm.sources.add({voiceStart:0,voiceEnd:2});
assert.equal(c.liveAudible(),true);
c.pcm.ctx.state='suspended';assert.equal(c.liveAudible(),false,'suspended PCM is not audible');
c.pcm.ctx.state='running';c.pcm.ctx.currentTime=3;assert.equal(c.liveAudible(),false,'finished source is not audible');
c.pcm.ctx.currentTime=-1;assert.equal(c.liveAudible(),false,'future queued PCM is not audible');
c.Listen.pos=()=>null;c.Listen.audible=()=>true;assert.equal(c.liveAudible(),true,'collapsed material playback is still audible');
console.log('PASS actual audio readiness/clock, no short-answer filtering while loading or suspended');
