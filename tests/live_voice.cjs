const assert=require('node:assert/strict');
const LiveVoice=require('../static/live-voice.js');
class Socket {
  static OPEN=1; static instances=[];
  constructor(){this.readyState=0;this.bufferedAmount=0;this.sent=[];Socket.instances.push(this);}
  send(v){this.sent.push(v)} close(){this.readyState=3;this.onclose?.()}
  open(){this.readyState=1;this.onopen()}
  event(e){this.onmessage({data:JSON.stringify(e)})}
}
(async()=>{
 const events=[],errors=[];
 const client=LiveVoice.create({WebSocket:Socket,event:e=>events.push(e),error:e=>errors.push(e)});
 let ready=client.start('ws://test',{});let first=Socket.instances.at(-1);first.open();first.event({type:'ready'});assert.equal(await ready,true);
 client.frame(new Int16Array([1,2]).buffer);assert(first.sent.at(-1) instanceof ArrayBuffer);
 client.pause();let count=first.sent.length;client.frame(new Int16Array([1]).buffer);assert.equal(first.sent.length,count);
 client.resume();client.frame(new Int16Array([1]).buffer);assert(first.sent.at(-1) instanceof ArrayBuffer);
 client.close();ready=client.start('ws://test',{});let next=Socket.instances.at(-1);next.open();next.event({type:'ready'});await ready;
 first.event({type:'sentence',text:'stale'});assert(!events.some(e=>e.text==='stale'));
 next.bufferedAmount=300000;client.frame(new Int16Array([1]).buffer);assert.equal(errors.length,1);assert.equal(client.active,false);
 console.log('PASS live voice stale socket, pause/resume and bounded send queue');
})();
