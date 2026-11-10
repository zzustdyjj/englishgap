(function(root){
  function createTracker(report,clock){
    const ids=new Map(),chunks=[];let active=true,last='',sequence=0;
    function poll(){
      if(!active)return;
      const now=clock();let heard=null;
      for(const c of chunks)if(c.at<=now)heard=c;
      if(!heard)return;
      const row=ids.get(heard.index);if(!row)return;
      const offset=Math.min(row.duration,Math.round(heard.offset+Math.min(heard.duration,Math.max(0,now-heard.at))*1000));
      const key=row.id+':'+offset;if(key===last)return;last=key;
      report({sentence_id:row.id,offset_ms:offset,sequence:++sequence,ended:offset>=row.duration});
    }
    return {register(index,id,duration){ids.set(index,{id,duration});poll()},
      chunk(index,at,duration,offset){chunks.push({index,at,duration,offset})},poll,
      stop(){poll();active=false},get sequence(){return sequence}};
  }
  const api={createTracker};if(typeof module!=='undefined')module.exports=api;else root.TutorAudio=api;
})(typeof window==='undefined'?globalThis:window);
