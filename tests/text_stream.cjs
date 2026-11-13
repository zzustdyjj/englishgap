const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('static/app.js','utf8');
async function run(events, {audio=null,spoken=false}={}) {
  const notices=[],elements=[],reads=[];
  const element=()=>({dataset:{},remove(){this.removed=true;},append(){},replaceChildren(){},replaceWith(){}});
  const c={console,FormData,URL,Error,TypeError,window:{},state:{sending:false},currentPage:'chat',
    $:()=>element(),h:(_tag,_attrs,text)=>{const e=element();e.textContent=text;elements.push(e);return e;},
    setSending(on){c.state.sending=on;},ensureConversation:async()=>1,appendMessage:element,
    captionYou(){},captionAi(){},scrollToBottom(){},nearBottom:()=>false,renderReply:()=>[],
    Listen:{pos:()=>null,state:()=>null},fetch:async()=>({ok:true,status:200}),
    readEvents:async(_,callback)=>{events.forEach(callback);},toast:t=>notices.push(t),isNoSpeech:()=>false,
    markFailed(){},failTurn(){},setTopbar(){},buildMessage:element,speech:{turn:0},handleMarker(){},readAloud:t=>reads.push(t)};
  vm.createContext(c);vm.runInContext(source.slice(source.indexOf('async function sendText('),source.indexOf('function markFailed(')),c);
  await c.sendText('hello',null,audio,{spoken});return {notices,ai:elements[audio?1:0],heard:audio?elements[0]:null,state:c.state,reads};
}
(async()=>{
  const interrupted=await run([{type:'delta',text:'已经生成的回答'}]);
  assert.ok(interrupted.notices.some(x=>/中断/.test(x)),'EOF 缺少 done 必须提示');
  assert.ok(!interrupted.ai.removed,'已生成的文字不能消失');
  assert.equal(interrupted.state.sending,false);
  const explicit=await run([{type:'delta',text:'部分回答'},{type:'error',detail:'连接中断'}]);
  assert.equal(explicit.notices.length,1,'同一次中断只提示一次');
  assert.ok(!explicit.ai.removed);
  const finalized=await run([{type:'user',message:{id:1,text:'hello'}},{type:'delta',text:'部分回答'},
    {type:'error',detail:'连接中断'},{type:'transcript',text:'Hello from audio'},
    {type:'done',message:{text:'服务器保存的部分回答',markers:[]}}],{audio:new Blob(['test audio']),spoken:true});
  assert.equal(finalized.state.pending,true,'业务错误后仍应接收服务器保存结果');
  assert.equal(finalized.notices.length,1);
  assert.equal(finalized.heard.textContent,'Hello from audio');
  assert.equal(finalized.reads.length,0,'中断的回答不自动朗读');
  console.log('PASS 文本流中断明确提示并保留部分回答');
})().catch(e=>{console.error(e);process.exitCode=1;});
