const assert=require('node:assert/strict');
const LiveVoice=require('../static/live-voice.js');
class Socket {
  static OPEN=1; static instances=[];
  constructor(){this.readyState=0;this.bufferedAmount=0;this.sent=[];Socket.instances.push(this);}
  send(v){this.sent.push(v)} close(){this.readyState=3;this.onclose?.({code:1000})}
  open(){this.readyState=1;this.onopen()}
  event(e){this.onmessage({data:JSON.stringify(e)})}
  drop(code=1006){this.readyState=3;this.onclose({code})}
}
function setup(){
  let seq=0;const timers=new Map(),events=[],errors=[];
  const client=LiveVoice.create({WebSocket:Socket,event:e=>events.push(e),error:e=>errors.push(e),
    setTimeout(fn,ms){const id=++seq;timers.set(id,{fn,ms});return id},clearTimeout(id){timers.delete(id)}});
  return {client,events,errors,timers,tick(ms){for(const [id,t] of [...timers])if(t.ms===ms){timers.delete(id);t.fn();}}};
}
async function connect(x){const p=x.client.start('ws://test',{});const s=Socket.instances.at(-1);s.open();s.event({type:'ready'});await p;return s;}
(async()=>{
  const x=setup(),old=await connect(x);x.client.pause();old.drop();
  assert.equal(x.client.active,true,'恢复期间仍属于实时通话，不能回落兼容录音');
  assert.equal(x.client.ready,false);assert.equal(x.errors.length,0);
  assert(x.events.some(e=>e.type==='reconnecting'));
  assert.equal(x.client.frame(new Int16Array([3]).buffer),false);
  x.tick(500);const next=Socket.instances.at(-1);assert.notEqual(next,old);
  next.open();next.event({type:'ready'});
  assert(next.sent.some(e=>typeof e==='string'&&JSON.parse(e).type==='pause'),'恢复必须保留用户静音');
  assert(!next.sent.some(e=>e instanceof ArrayBuffer),'绝不重发不确定是否已提交的旧输入');
  old.event({type:'sentence',text:'stale'});assert(!x.events.some(e=>e.text==='stale'));
  next.drop();const before=Socket.instances.length;x.client.close();x.tick(1200);
  assert.equal(Socket.instances.length,before,'主动挂断取消重连');
  const y=setup();let s=await connect(y);
  for(const delay of [500,1200,2500]){s.drop();y.tick(delay);s=Socket.instances.at(-1);s.open();s.event({type:'ready'});}
  s.drop();assert.equal(y.errors.length,1,'反复掉线应有上限');assert.equal(y.client.active,false);
  const z=setup();s=await connect(z);s.drop(1008);assert.equal(z.errors.length,1);assert.equal(z.client.active,false);
  console.log('PASS bounded reconnect, pause retention, no audio replay, no stale events and explicit hangup');
})().catch(e=>{console.error(e);process.exitCode=1});
