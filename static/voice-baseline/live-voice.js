/* A socket owns one call. Late events from a replaced call can never reach its UI. */
(function(root){
  function create(options){
    const WS=options.WebSocket||root.WebSocket;
    let socket=null,generation=0,ready=false,paused=false,timer=null,resolveStart=null;
    function close(){
      generation++;ready=false;paused=false;clearTimeout(timer);
      const old=socket;socket=null;resolveStart?.(false);resolveStart=null;old?.close();
    }
    function fail(message){close();options.error?.(message);}
    function start(url,metadata){
      close();const own=generation;
      return new Promise(resolve=>{
        resolveStart=resolve;
        try{socket=new WS(url)}catch{fail('实时语音连接失败，请重新开启通话');return;}
        const ws=socket,current=()=>generation===own&&socket===ws;
        timer=setTimeout(()=>{if(current())fail('实时语音连接超时，请重新开启通话');},15000);
        ws.onopen=()=>{if(current())ws.send(JSON.stringify({type:'start',...metadata}));};
        ws.onmessage=event=>{
          if(!current())return;
          let packet;try{packet=JSON.parse(event.data)}catch{fail('收到的语音数据不完整，请重试');return;}
          if(packet.type==='ready'){ready=true;clearTimeout(timer);resolveStart?.(true);resolveStart=null;}
          else if(packet.type==='compatibility'){options.event?.(packet);close();return;}
          else if(packet.type==='error'){fail(packet.detail||'实时语音连接中断');return;}
          options.event?.(packet);
        };
        ws.onerror=()=>{if(current())fail('实时语音连接失败，请检查网络后重试');};
        ws.onclose=()=>{if(current())fail('实时语音连接断开，请重新开启通话');};
      });
    }
    function control(type){if(ready&&socket?.readyState===WS.OPEN)socket.send(JSON.stringify({type}));}
    return {start,close,get active(){return !!socket},get ready(){return ready},
      pause(){paused=true;control('pause')},resume(){paused=false;control('resume')},
      context(value){if(ready)socket.send(JSON.stringify({type:'context',...value}))},
      playback(value){if(ready)socket.send(JSON.stringify({type:'playback',...value}))},
      acknowledge(value){if(ready)socket.send(JSON.stringify({type:'tutor_ack',...value}))},
      frame(buffer){
        if(!ready||paused||!socket||socket.readyState!==WS.OPEN)return false;
        if(socket.bufferedAmount>256000){fail('网络跟不上语音，已暂停收音，请重试');return false;}
        socket.send(buffer);return true;
      }};
  }
  const api={create};if(typeof module!=='undefined')module.exports=api;else root.LiveVoice=api;
})(typeof window==='undefined'?globalThis:window);
