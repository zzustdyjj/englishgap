/* Native microphone session ownership and screenshot-before-listen ordering. */
(() => {
  function decodePcm(base64) {
    const bin=atob(base64), out=new Float32Array(Math.floor(bin.length/2));
    for(let i=0;i<out.length;i++) {
      let sample=bin.charCodeAt(i*2)|(bin.charCodeAt(i*2+1)<<8);
      if(sample>=32768)sample-=65536;
      out[i]=sample/32768;
    }
    return out;
  }
  function create({start,stop,frame}) {
    let epoch=0, live=false, pending=null;
    return {
      start() {
        if(pending)return pending;
        const request=++epoch;
        const work=(async()=>{
          try {
            const info=await start(request);
            if(request!==epoch){await stop(request);return false;}
            live=true;return info;
          } catch(error) { if(request!==epoch)return false;throw error; }
        })();
        pending=work;
        work.finally(()=>{if(pending===work)pending=null;}).catch(()=>{});
        return work;
      },
      stop(){const previous=epoch;epoch++;live=false;pending=null;return stop(previous);},
      frame(data,session){if(live && (session==null||session===epoch))frame(decodePcm(data));}
    };
  }
  async function ask({image,attach,wake,ready,active=()=>true,rollback=()=>{}}) {
    try {
      if(image)await attach(image);
      if(!active())return false;
      const ok=await wake();
      if(!active())return false;
      if(!ok)await rollback();
      await ready(!!ok);
      return !!ok;
    } catch(error) { await rollback();await ready(false,error.message);return false; }
  }
  window.EdgeVoice={decodePcm,create,ask};
})();
