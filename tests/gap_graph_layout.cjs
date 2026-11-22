// node tests/gap_graph_layout.cjs —— 图谱种子布局与力模拟
const assert = require("node:assert/strict");
(async () => {
  const {visibleIds, seedPositions, createSim, RADII} = await import("../static/gap-graph-layout.js");
  // 两个大类，各两个分支，每个分支两个叶子；只有 A 的第一个叶子和 B 的最后一个叶子有卡
  const nodes = [{id: "root", kind: "root", depth: 0, count: 0}], edges = [];
  const add = (n) => { nodes.push(n); if (n.parent) edges.push({source: n.parent, target: n.id, kind: n.kind === "gap" ? "attach" : "tree"}); };
  for (const c of ["A", "B"]) {
    add({id: c, kind: "category", parent: "root", depth: 1, category: c, count: 0});
    for (const b of ["x", "y"]) {
      add({id: `${c}/${b}`, kind: "branch", parent: c, depth: 2, category: c, count: 0});
      for (const l of ["1", "2"]) add({id: `${c}/${b}/${l}`, kind: "leaf", parent: `${c}/${b}`, depth: 3, category: c, count: 0});
    }
  }
  const cards = (leaf, n, from = 0) => Array.from({length: n}, (_, i) => ({id: `gap:${leaf}:${i + from}`, kind: "gap", parent: leaf,
    leaf, category: leaf[0], day: `2026-11-${String(10 + (i % 5)).padStart(2, "0")}`, episode: `e${Math.floor(i / 2)}`, gap_id: i + from}));
  const withCards = (extra = []) => {
    const all = [...nodes.map(n => ({...n})), ...cards("A/x/1", 40), ...cards("B/y/2", 12), ...extra];
    for (const g of all.filter(n => n.kind === "gap")) for (let p = all.find(n => n.id === g.parent); p; p = all.find(n => n.id === p.parent)) p.count++;
    return all;
  };
  const all = withCards();
  const gapEdges = all.filter(n => n.kind === "gap").map(g => ({source: g.parent, target: g.id, kind: "attach"}));
  const lean = visibleIds(all), full = visibleIds(all, {full: true});
  assert.ok(!lean.has("A/y/2") && lean.has("A/x/1") && full.has("A/y/2"), "紧凑骨架只留有卡的路径");
  assert.ok(visibleIds(all, {until: "2026-11-11"}).size < lean.size, "回放：只显示截止日期以前的卡");

  const seeds = seedPositions(all, lean);
  assert.deepEqual(seeds, seedPositions(all, lean), "同样的数据算出同样的坐标");
  for (const id of lean) assert.ok(seeds[id] && isFinite(seeds[id].x) && isFinite(seeds[id].y), "每个可见节点都有坐标 " + id);
  for (const n of all) if (lean.has(n.id) && n.kind !== "gap" && n.kind !== "root")
    assert.ok(Math.abs(Math.hypot(seeds[n.id].x, seeds[n.id].y) - RADII[n.depth]) < 1e-6, "骨架按层级落在各自的圈上");
  // 隐藏的空叶子不占角度：紧凑骨架里有卡的叶子更贴近自己大类的方向
  const angle = (s, id) => Math.atan2(s[id].y, s[id].x);
  const fullSeeds = seedPositions(all, full);
  const spread = s => Math.abs(angle(s, "A/x/1") - angle(s, "A")) + Math.abs(angle(s, "B/y/2") - angle(s, "B"));
  assert.ok(spread(seeds) < spread(fullSeeds), "紧凑骨架里叶子更靠近自己的大类方向");

  // 新增一张卡，已有骨架只轻微移动
  const more = withCards(cards("A/x/1", 1, 99));
  const seeds2 = seedPositions(more, visibleIds(more));
  for (const id of lean) if (!id.startsWith("gap:")) assert.ok(Math.hypot(seeds[id].x - seeds2[id].x, seeds[id].y - seeds2[id].y) < 25, "骨架不跳 " + id);

  // 力模拟：跑稳后骨架贴近种子，卡片之间不重叠
  const sim = createSim(all, [...edges, ...gapEdges]);
  sim.setSeeds(seeds, lean, id => all.find(n => n.id === id)?.parent);
  sim.place();
  for (let i = 0; i < 400 && !sim.settled(); i++) sim.tick();
  const live = sim.nodes.filter(s => s.on);
  for (const s of live) if (s.kind !== "gap") assert.ok(Math.hypot(s.x - s.ax, s.y - s.ay) < 40, "骨架贴近种子 " + s.id);
  const gaps = live.filter(s => s.kind === "gap");
  let closest = Infinity;
  for (const a of gaps) for (const b of gaps) if (a !== b) closest = Math.min(closest, Math.hypot(a.x - b.x, a.y - b.y));
  assert.ok(closest > 3, "卡片之间留有间隙，最近 " + closest.toFixed(1));
  console.log("PASS seeds deterministic, lean skeleton, stable insert, settled sim");
})().catch(err => { console.error(err); process.exitCode = 1; });
