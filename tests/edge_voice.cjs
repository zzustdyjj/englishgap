const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const src=fs.readFileSync('static/edge-voice.js','utf8');
const events=[];
const c={console,atob,Float32Array,DataView,Uint8Array,window:{},setTimeout,clearTimeout};vm.createContext(c);vm.runInContext(src,c);
const flow=c.window.EdgeVoice;
assert.ok(flow,'EdgeVoice exists');
const samples=flow.decodePcm(Buffer.from([0,0,0,64,0,128,255,127]).toString('base64'));
assert.equal(samples[0],0);assert.equal(samples[1],.5);assert.equal(samples[2],-1);assert.ok(samples[3]>.99);
(async()=>{
 let resolveStart;let on=false;
 const session=flow.create({start:()=>new Promise(r=>resolveStart=r),stop:()=>{on=false;events.push('stop');},frame:()=>events.push('frame')});
 const starting=session.start();session.stop();on=true;resolveStart({rate:16000});assert.equal(await starting,false);assert.equal(on,false,'late native start cannot revive ended call');
 let attached=false;
 await flow.ask({image:'abc',attach:async()=>{attached=true;events.push('attach');},wake:async()=>{assert.ok(attached,'image before mic');events.push('wake');return true;},ready:async ok=>events.push(ok?'ready':'fail')});
 assert.deepEqual(events.slice(-3),['attach','wake','ready']);
 let woke=false;
 await flow.ask({image:'abc',attach:async()=>{throw Error('bad image');},wake:async()=>{woke=true;},ready:async ok=>assert.equal(ok,false)});
 assert.equal(woke,false,'attachment failure must not start mic');
 // A screenshot transaction must roll back even while conversation loading is pending.
 const app=fs.readFileSync('static/app.js','utf8');
 function between(start,end){return app.slice(app.indexOf(start),app.indexOf(end,app.indexOf(start)));}
 let finishConversation, micStarts=0;
 const oldRef={name:'manual-draft.jpg'};
 Object.assign(c,{$:()=>null,EdgeVoice:flow,File,voiceIntent:0,Iris:{setCallActive(){}},state:{awake:false,status:{unified_audio:false}},hf:{on:false,muted:false},hc:{refs:[oldRef]},
  irisPlugin:()=>({takeEdge:async()=>({id:7,image:'YWJj',hadCall:false,wasMuted:false}),edgeReady:async()=>{}}),
  base64ToFile:()=>({name:'captured.jpg'}),selectDockMode(){},renderRefs(){},showPage(){},closeComposer(){},unlockAudio(){},stopPlayback(){},voiceVisual(){},toast(){},
  ensureConversation:()=>new Promise(r=>finishConversation=r),hfStart:async()=>{micStarts++;c.hf.on=true;},hfStop:()=>{c.hf.on=false;}});
 vm.runInContext(between('async function wakeIris(','// 暂停：'),c);
 vm.runInContext(between('function sleepIris()','// Iris 的样子'),c);
 vm.runInContext(between('async function takeEdgeQuestion()','async function listenToEdge()'),c);
 const asking=vm.runInContext('takeEdgeQuestion()',c);await new Promise(r=>setTimeout(r,0));
 assert.equal(c.hc.refs[0].name,'captured.jpg');
 vm.runInContext('cancelEdgeQuestion(7)',c);
 assert.equal(c.hc.refs[0],oldRef,'cancel restores the previous manual draft');
 finishConversation();await asking;
 assert.equal(micStarts,0,'cancel during slow conversation load cannot open microphone later');
 assert.equal(c.state.awake,false);
 c.ensureConversation=async()=>{};
 c.irisPlugin=()=>({takeEdge:async()=>({id:8,image:'YWJj',hadCall:false,wasMuted:false}),edgeReady:async()=>{}});
 await vm.runInContext('takeEdgeQuestion()',c);
 assert.equal(c.hc.refs[0].name,'captured.jpg');
 vm.runInContext('sleepIris()',c);
 assert.equal(c.hc.refs[0],oldRef,'ending an unasked capture must not attach it to the next unrelated question');
 console.log('Edge microphone cancellation, PCM and screenshot ordering passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
