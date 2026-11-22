// node tests/gap_graph_layout.cjs —— 图谱的圆盘布局与力模拟
const assert = require("node:assert/strict");
(async () => {
  const {visibleIds, seedPositions, createSim, SPACING} = await import("../static/gap-graph-layout.js");
  // 三个大类，卡数很不均匀：A 120 张，B 15 张，C 2 张
  const nodes = [{id: "root", kind: "root", depth: 0, count: 0}], edges = [];
  const add = n => { nodes.push(n); if (n.parent) edges.push({source: n.parent, target: n.id, kind: n.kind === "gap" ? "attach" : "tree"}); };
  for (const c of ["A", "B", "C"]) {
    add({id: c, kind: "category", parent: "root", depth: 1, category: c, count: 0});
    for (const b of ["x", "y"]) {
      add({id: `${c}/${b}`, kind: "branch", parent: c, depth: 2, category: c, count: 0});
      for (const l of ["1", "2", "3"]) add({id: `${c}/${b}/${l}`, kind: "leaf", parent: `${c}/${b}`, depth: 3, category: c, count: 0});
    }
  }
  const cards = (leaf, n, from = 0) => Array.from({length: n}, (_, i) => ({id: `gap:${leaf}:${i + from}`, kind: "gap", parent: leaf,
    leaf, category: leaf[0], day: `2026-11-${String(10 + (i % 5)).padStart(2, "0")}`, episode: `e${Math.floor(i / 2)}`, gap_id: i + from}));
  const build = (extra = []) => {
    const all = [...nodes.map(n => ({...n})), ...cards("A/x/1", 70), ...cards("A/y/2", 50), ...cards("B/x/3", 15), ...cards("C/y/1", 2), ...extra];
    for (const g of all.filter(n => n.kind === "gap"))
      for (let p = all.find(n => n.id === g.parent); p; p = all.find(n => n.id === p.parent)) p.count++;
    return all;
  };
  const all = build();
  const gapEdges = all.filter(n => n.kind === "gap").map(g => ({source: g.parent, target: g.id, kind: "attach"}));
  const lean = visibleIds(all), full = visibleIds(all, {full: true});
  assert.ok(!lean.has("A/x/2") && lean.has("A/x/1") && full.has("A/x/2"), "紧凑骨架只留有卡的路径");
  assert.ok(visibleIds(all, {until: "2026-11-11"}).size < lean.size, "回放：只显示截止日期以前的卡");

  const seeds = seedPositions(all, lean);
  assert.deepEqual(seeds, seedPositions(all, lean), "同样的数据算出同样的坐标");
  for (const id of lean) assert.ok(seeds[id] && isFinite(seeds[id].x) && isFinite(seeds[id].y), "每个可见节点都有坐标 " + id);
  // 整体是个圆：所有点都在半径 R 以内，而且四个方向都铺到了
  const R = seeds.__R, ids = [...lean].filter(id => id !== "root");
  for (const id of ids) assert.ok(Math.hypot(seeds[id].x, seeds[id].y) <= R + 1e-6, "在圆盘里 " + id);
  for (const [sx, sy] of [[1, 0], [-1, 0], [0, 1], [0, -1]])
    assert.ok(ids.some(id => seeds[id].x * sx + seeds[id].y * sy > R * .6), "四个方向都铺满");
  // 每类是一块连续的地：同一类的点，相隔不到 2.5 个点距就算连着，整类只有一个连通块
  const byCat = {};
  for (const id of ids) { const c = all.find(n => n.id === id).category; (byCat[c] ||= []).push(seeds[id]); }
  const center = P => ({x: P.reduce((s, p) => s + p.x, 0) / P.length, y: P.reduce((s, p) => s + p.y, 0) / P.length});
  const centers = Object.fromEntries(Object.entries(byCat).map(([c, P]) => [c, center(P)]));
  for (const [c, P] of Object.entries(byCat)) {
    const seen = new Set([0]), queue = [0];
    while (queue.length) {
      const i = queue.pop();
      P.forEach((p, j) => { if (!seen.has(j) && Math.hypot(p.x - P[i].x, p.y - P[i].y) < SPACING * 2.5) { seen.add(j); queue.push(j); } });
    }
    assert.equal(seen.size, P.length, `类 ${c} 连成一块`);
  }
  // 小类也有一块地：只有 2 张卡的 C，和 A 的重心隔开足够远
  assert.ok(Math.hypot(centers.C.x - centers.A.x, centers.C.y - centers.A.y) > R * .4, "小类不被大类吞掉");
  // 新增一张卡，骨架只轻微挪动
  const more = build(cards("A/x/1", 1, 99));
  const seeds2 = seedPositions(more, visibleIds(more));
  for (const id of ids) if (!id.startsWith("gap:"))
    assert.ok(Math.hypot(seeds[id].x - seeds2[id].x, seeds[id].y - seeds2[id].y) < SPACING * 4, "骨架不跳 " + id);

  // 力模拟：跑稳后都贴近自己的点位、留在圆墙里，卡片之间不重叠
  const sim = createSim(all, [...edges, ...gapEdges]);
  sim.setSeeds(seeds, lean, id => all.find(n => n.id === id)?.parent);
  sim.place();
  for (let i = 0; i < 500 && !sim.settled(); i++) sim.tick();
  const live = sim.nodes.filter(s => s.on && s.kind !== "root");
  for (const s of live) {
    assert.ok(Math.hypot(s.x - s.ax, s.y - s.ay) < SPACING * 3, "贴近点位 " + s.id);
    assert.ok(Math.hypot(s.x, s.y) <= sim.wall + SPACING, "在圆墙里 " + s.id);
  }
  const gaps = live.filter(s => s.kind === "gap");
  let closest = Infinity;
  for (const a of gaps) for (const b of gaps) if (a !== b) closest = Math.min(closest, Math.hypot(a.x - b.x, a.y - b.y));
  assert.ok(closest > 3, "卡片之间留有间隙，最近 " + closest.toFixed(1));
  console.log("PASS disk: deterministic, round, contiguous regions, small category kept, stable insert, settled sim");
})().catch(err => { console.error(err); process.exitCode = 1; });
