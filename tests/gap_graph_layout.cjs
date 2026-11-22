const assert = require("node:assert/strict");
(async () => {
  const { layoutGraph } = await import("../static/gap-graph-layout.js");
  const base = [{id:"root",kind:"root"}, ...["A","B"].flatMap(c => [
    {id:c, kind:"category", parent:"root", depth:1,count:5},
    {id:c+"/leaf",kind:"leaf",parent:c,depth:2,count:5},
  ])];
  const cards = Array.from({length:110},(_,i) => ({id:"gap:"+i, kind:"gap",leaf:i%2?"A/leaf":"B/leaf",episode:"1#"+Math.floor(i/2)}));
  const first = layoutGraph([...base,...cards]);
  assert.deepEqual(first, layoutGraph([...base,...cards]));
  const more = layoutGraph([...base.map(n=>({...n,count:10})),...cards,{id:"gap:110",kind:"gap",leaf:"A/leaf"}], first);
  for (const n of [...base,...cards]) assert.deepEqual(first[n.id],more[n.id]);
  for (const a of cards) for (const b of cards) if (a!==b) assert.ok(Math.hypot(first[a.id].x-first[b.id].x,first[a.id].y-first[b.id].y)>=18);
  console.log("PASS layout stability, incremental insert, gap separation");
})().catch(err=>{console.error(err); process.exitCode=1});
