/* A socket owns one call. Late events from a replaced call can never reach its UI. */
(function(root){
  function create(options){
    const WS=options.WebSocket||root.WebSocket;
    const later=options.setTimeout||setTimeout,clear=options.clearTimeout||clearTimeout;
    let socket=null,generation=0,ready=false,paused=false,timer=null,resolveStart=null;
    let recovering=false,retryTimer=null,stableTimer=null,attempts=0,connected=false,target=null;
    function close(){
      generation++;ready=false;paused=false;clear(timer);clear(retryTimer);clear(stableTimer);
      recovering=false;connected=false;attempts=0;target=null;
      const old=socket;socket=null;resolveStart?.(false);resolveStart=null;old?.close();
    }
    function fail(message){close();options.error?.(message);}
    function lost(message,canRetry=true){
      if(!canRetry||!connected||attempts>=3){fail(message);return;}
      ready=false;recovering=true;clear(timer);clear(stableTimer);
      const old=socket;socket=null;old?.close();
      const own=generation,delay=[500,1200,2500][attempts++];
      options.event?.({type:'reconnecting',attempt:attempts});
      retryTimer=later(()=>{if(generation===own&&target)connect(own);},delay);
    }
    function start(url,metadata){
      close();const own=generation;
      target={url,metadata};
      return new Promise(resolve=>{
        resolveStart=resolve;
        connect(own);
      });
    }
    function connect(own){
        try{socket=new WS(target.url)}catch{lost('实时语音连接失败，请重新开启通话');return;}
        const ws=socket,current=()=>generation===own&&socket===ws;
        timer=later(()=>{if(current())lost('实时语音连接超时，请重新开启通话');},connected?8000:15000);
        ws.onopen=()=>{if(current())ws.send(JSON.stringify({type:'start',...target.metadata}));};
        ws.onmessage=event=>{
          if(!current())return;
          let packet;try{packet=JSON.parse(event.data)}catch{fail('收到的语音数据不完整，请重试');return;}
          if(packet.type==='ready'){
            packet.reconnected=recovering;recovering=false;ready=true;connected=true;clear(timer);
            if(paused)control('pause');
            stableTimer=later(()=>{if(current())attempts=0;},30000);
            resolveStart?.(true);resolveStart=null;
          }
          else if(packet.type==='compatibility'){options.event?.(packet);close();return;}
          else if(packet.type==='error'){
            lost(packet.detail||'实时语音连接中断',
              ['connection_failed','ConnectionClosedError','ConnectionClosedOK','provider_error','response_timeout','response_ownership_lost','speech_endpoint_timeout'].includes(packet.code));return;
          }
          options.event?.(packet);
        };
        ws.onerror=()=>{if(current())lost('实时语音连接失败，请检查网络后重试');};
        ws.onclose=event=>{if(current())lost('实时语音连接断开，请重新开启通话',event?.code!==1008);};
    }
    function send(value){
      if(!ready||socket?.readyState!==WS.OPEN)return false;
      try{socket.send(value);return true;}catch{lost('语音发送中断，正在恢复');return false;}
    }
    function control(type){send(JSON.stringify({type}));}
    return {start,close,get active(){return !!socket||recovering},get ready(){return ready},get recovering(){return recovering},
      pause(){paused=true;control('pause')},resume(){paused=false;control('resume')},
      context(value){if(target)target.metadata={...target.metadata,...value};send(JSON.stringify({type:'context',...value}))},
      playback(value){send(JSON.stringify({type:'playback',...value}))},
      acknowledge(value){send(JSON.stringify({type:'tutor_ack',...value}))},
      intentAcknowledge(value){return send(JSON.stringify({type:'intent_ack',...value}))},
      messageDeleted(id){return send(JSON.stringify({type:'message_deleted',message_id:id}))},
      typed(text,message_id=null){return send(JSON.stringify({type:'typed',text,...(message_id?{message_id}:{})}))}, // 通话中打字（或带截图）：直接发进这通电话
      metric(value){send(JSON.stringify({type:'playback_event',...value}))},
      playbackState(value){return send(JSON.stringify({type:'playback_state',...value}))},
      frame(buffer){
        if(!ready||paused||!socket||socket.readyState!==WS.OPEN)return false;
        if(socket.bufferedAmount>256000){fail('网络跟不上语音，已暂停收音，请重试');return false;}
        return send(buffer);
      }};
  }
  const api={create};if(typeof module!=='undefined')module.exports=api;else root.LiveVoice=api;
})(typeof window==='undefined'?globalThis:window);
