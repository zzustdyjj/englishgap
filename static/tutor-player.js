(function(root){
  function create(options){
    let active=null,generation=0,timer=null;const seen=new Set();
    function cancel(){generation++;clearTimeout(timer);timer=null;active=null;seen.clear();}
    function receive(command){
      const id=command.plan_id+':'+command.revision;
      if(active!==id){options.stop();cancel();active=id;}
      const key=id+':'+command.step_id;if(seen.has(key))return;seen.add(key);
      const own=generation;let settled=false;
      function finish(ok){
        if(settled||generation!==own)return;settled=true;
        options.ack({plan_id:command.plan_id,step_id:command.step_id,revision:command.revision,status:ok?'ended':'failed'});
      }
      if(command.kind==='wait'){options.wait(command);return;}
      if(command.kind==='pause'){timer=setTimeout(()=>finish(true),command.seconds*1000);return;}
      options.enqueue({url:command.url,text:command.text,rate:command.rate||1,finish,
        progress:ms=>options.progress?.(command,ms+(command.start_ms||0)),strict:true});
    }
    return {receive,cancel};
  }
  const api={create};if(typeof module!=='undefined')module.exports=api;else root.TutorPlayer=api;
})(typeof window==='undefined'?globalThis:window);
