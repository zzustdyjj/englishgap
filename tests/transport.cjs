const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const modulePath = 'static/core/transport.js';
const ctx = {window:{}, TextDecoder, Error};
vm.createContext(ctx);
if (fs.existsSync(modulePath)) vm.runInContext(fs.readFileSync(modulePath,'utf8'), ctx);
else {
  const code = fs.readFileSync('static/app.js','utf8');
  vm.runInContext(code.slice(code.indexOf('async function readEvents('),code.indexOf('function setSending(')),ctx);
  ctx.window.SaturnTransport={readEvents:ctx.readEvents};
}
const read = ctx.window.SaturnTransport.readEvents;
function response(text, split=1) {
  const bytes=new TextEncoder().encode(text);let offset=0;
  const status={cancelled:false,released:false};
  return {status,body:{getReader:()=>({
    async read(){if(offset===bytes.length)return {done:true};const value=bytes.slice(offset,offset+=Math.min(split,bytes.length-offset));return {value,done:false};},
    async cancel(){status.cancelled=true;},releaseLock(){status.released=true;}
  })}};
}
const cases=[];const test=(name,fn)=>cases.push([name,fn]);
test('跨字节中文、CRLF、注释、无空格及多行 data 均正确读取',async()=>{
  const res=response(': ping\r\ndata:{"type":"delta",\r\ndata: "text":"你好"}\r\n\r\ndata: {"type":"done"}\n\n');
  const events=[];await read(res,e=>events.push(e));
  assert.deepEqual(JSON.parse(JSON.stringify(events)),[{type:'delta',text:'你好'},{type:'done'}]);
  assert.equal(res.status.released,true);assert.equal(res.status.cancelled,false);
});
test('事件回调失败要取消网络读取并释放锁',async()=>{
  const res=response('data: {"type":"error"}\n\ndata: {"type":"done"}\n\n',1000);
  await assert.rejects(read(res,()=>{throw new Error('stop');}),/stop/);
  assert.equal(res.status.cancelled,true);assert.equal(res.status.released,true);
});
test('未完成的 SSE 帧不能当作已完成事件',async()=>{
  const res=response('data: {"type":"done"}');const events=[];
  await read(res,e=>events.push(e));assert.equal(events.length,0);assert.equal(res.status.released,true);
});
test('异源响应不能覆盖或触发本页账户切换',async()=>{
  let responseId='owner';const redirects=[];
  const c={URL,Headers,Request,location:{href:'https://example.test/',origin:'https://example.test',replace:p=>redirects.push(p)}};
  c.window=c;c.parent=c;c.addEventListener=()=>{};c.fetch=async()=>({status:200,headers:new Headers({'X-Saturn-Account':responseId})});
  vm.createContext(c);vm.runInContext(fs.readFileSync('static/account-transport.js','utf8'),c);
  await c.fetch('/api/status');responseId='external';await c.fetch('https://media.test/audio');
  assert.equal(c.saturnAccountId,'owner');assert.equal(redirects.length,0);
});
(async()=>{let failed=0;for(const [name,fn]of cases){try{await fn();console.log('PASS '+name);}catch(e){failed++;console.error('FAIL '+name+': '+e.message);}}if(failed)process.exitCode=1;})();
