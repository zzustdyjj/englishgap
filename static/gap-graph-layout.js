// GAP 图谱的布局与力模拟，不碰 DOM，浏览器和 node 测试都能用。
// 骨架 = 分类树：根在圆心，六大类在第一圈，越深越往外；GAP 挂在自己的叶子外侧，按黄金角排成一小簇。
// 种子坐标只由「当前可见的节点」和它们的卡数决定，同样的数据永远算出同样的图；
// 力模拟从种子出发，骨架被拉向种子（骨架引力），GAP 由连线挂着，拖一个点邻居会跟着动。

const GOLDEN = Math.PI * (3 - Math.sqrt(5));
export const RADII = [0, 120, 235, 340, 435, 520, 595];
const MIN_CATEGORY_ARC = Math.PI / 10;

export function visibleIds(nodes, {full = false, cards = true, until = null} = {}) {
  const ids = new Set();
  for (const n of nodes) {
    if (n.kind === "gap") { if (cards && (!until || n.day <= until)) ids.add(n.id); }
    else if (n.kind === "root" || n.kind === "category" || full || n.count > 0) ids.add(n.id);
  }
  return ids;
}

// 卡片在叶子簇里的顺序：同一段对话挨在一起，段内主卡在前，再按日期
function cardOrder(a, b) {
  return (a.day || "").localeCompare(b.day || "") || (a.episode || "").localeCompare(b.episode || "")
    || (a.role === "main" ? -1 : 0) - (b.role === "main" ? -1 : 0) || (a.gap_id || 0) - (b.gap_id || 0);
}

export function seedPositions(nodes, visible) {
  const kids = new Map(), cards = new Map(), pos = {};
  for (const n of nodes) {
    if (!visible.has(n.id) || n.kind === "root") continue;
    const map = n.kind === "gap" ? cards : kids;
    if (!map.has(n.parent)) map.set(n.parent, []);
    map.get(n.parent).push(n);
  }
  const weight = new Map();
  function measure(n) {
    const own = Math.sqrt((cards.get(n.id) || []).length) + (n.kind === "leaf" ? .6 : 0);
    const sum = (kids.get(n.id) || []).reduce((s, c) => s + measure(c), 0);
    const w = Math.max(own + sum, .6);
    weight.set(n.id, w);
    return w;
  }
  function place(parentId, start, arc) {
    const group = kids.get(parentId) || [];
    if (!group.length) return;
    const min = parentId === "root" ? Math.min(MIN_CATEGORY_ARC, arc / group.length) : 0;
    const total = group.reduce((s, n) => s + weight.get(n.id), 0);
    const free = arc - min * group.length;
    for (const n of group) {
      const span = min + free * weight.get(n.id) / total;
      const angle = start + span / 2, r = RADII[Math.min(n.depth, RADII.length - 1)];
      pos[n.id] = {x: r * Math.cos(angle), y: r * Math.sin(angle), angle};
      place(n.id, start, span);
      start += span;
    }
  }
  pos.root = {x: 0, y: 0, angle: 0};
  for (const c of kids.get("root") || []) measure(c);
  place("root", -Math.PI / 2, Math.PI * 2);
  for (const [leafId, list] of cards) {
    const leaf = pos[leafId];
    if (!leaf) continue;
    list.sort(cardOrder);
    const out = leaf.angle, cx = leaf.x + 24 * Math.cos(out), cy = leaf.y + 24 * Math.sin(out);
    list.forEach((n, i) => {
      const r = 9 * Math.sqrt(i + .5), a = out + i * GOLDEN;
      pos[n.id] = {x: cx + r * Math.cos(a), y: cy + r * Math.sin(a), angle: out};
    });
  }
  return pos;
}

// 默认的力参数；设置面板里的滑杆是这些值的倍数
export const FORCES = {anchor: .07, repel: 260, link: .5, linkLen: 1, center: .004, decay: .58};

export function createSim(nodes, edges) {
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  const S = nodes.map(n => ({id: n.id, kind: n.kind, x: 0, y: 0, vx: 0, vy: 0, ax: 0, ay: 0, on: false, fx: null, fy: null,
    q: {root: 3, category: 2.4, branch: 1.5, leaf: 1.1, gap: .32}[n.kind] || 1, deg: 0}));
  const L = edges.map(e => ({a: index.get(e.source), b: index.get(e.target), kind: e.kind, rest: 30}))
    .filter(e => e.a != null && e.b != null);
  for (const e of L) { S[e.a].deg++; S[e.b].deg++; }
  const sim = {nodes: S, links: L, alpha: 1, alphaTarget: 0, params: {...FORCES}, index};

  // 换了可见集合：新出现的点从父节点（或种子）的位置长出来，已有的点留在原地，再由力拉到新种子
  sim.setSeeds = (seeds, visible, parentOf) => {
    for (const s of S) {
      const seed = seeds[s.id], was = s.on;
      s.on = visible.has(s.id) && !!seed;
      if (!s.on) continue;
      s.ax = seed.x; s.ay = seed.y;
      if (!was) {
        const p = parentOf && S[index.get(parentOf(s.id))];
        const from = p && p.on && (p.x || p.y) ? p : seed;
        s.x = from.x + (Math.random() - .5) * 2; s.y = from.y + (Math.random() - .5) * 2; s.vx = s.vy = 0;
      }
    }
    for (const e of L) {
      const a = seeds[S[e.a].id], b = seeds[S[e.b].id];
      e.rest = a && b ? Math.max(8, Math.hypot(a.x - b.x, a.y - b.y)) : 30;
    }
  };
  sim.place = () => { for (const s of S) if (s.on) { s.x = s.ax; s.y = s.ay; s.vx = s.vy = 0; } };

  const grid = new Map(), CELL = 70;
  sim.tick = () => {
    const p = sim.params, alpha = sim.alpha;
    // 连线：弹簧拉向种子里的距离；同段连线弱一些、短一些
    for (const e of L) {
      const a = S[e.a], b = S[e.b];
      if (!a.on || !b.on) continue;
      const rest = e.kind === "tree" ? e.rest : e.kind === "attach" ? e.rest * p.linkLen : 46 * p.linkLen;
      const k = (e.kind === "tree" ? .7 : e.kind === "attach" ? .9 : .06) * p.link;
      let dx = b.x + b.vx - a.x - a.vx, dy = b.y + b.vy - a.y - a.vy;
      const l = Math.hypot(dx, dy) || 1e-3, f = (l - rest) / l * alpha * k;
      const bias = a.deg / (a.deg + b.deg);
      dx *= f; dy *= f;
      b.vx -= dx * bias; b.vy -= dy * bias; a.vx += dx * (1 - bias); a.vy += dy * (1 - bias);
    }
    // 近距离排斥：按格子找邻居，只算 70 以内，点再多也是线性的
    grid.clear();
    for (let i = 0; i < S.length; i++) {
      const s = S[i];
      if (!s.on) continue;
      const key = Math.floor(s.x / CELL) * 65536 + Math.floor(s.y / CELL);
      let cell = grid.get(key);
      if (!cell) grid.set(key, cell = []);
      cell.push(i);
    }
    const R2 = CELL * CELL;
    for (let i = 0; i < S.length; i++) {
      const s = S[i];
      if (!s.on) continue;
      const cx = Math.floor(s.x / CELL), cy = Math.floor(s.y / CELL);
      for (let gx = cx - 1; gx <= cx + 1; gx++) for (let gy = cy - 1; gy <= cy + 1; gy++) {
        const cell = grid.get(gx * 65536 + gy);
        if (!cell) continue;
        for (const j of cell) {
          if (j <= i) continue;
          const t = S[j];
          let dx = t.x - s.x, dy = t.y - s.y, d2 = dx * dx + dy * dy;
          if (d2 > R2) continue;
          if (d2 < 1) { dx = (i % 7 - 3) * .3 + .1; dy = (j % 5 - 2) * .3 + .1; d2 = dx * dx + dy * dy; }
          const f = p.repel * alpha / d2 * (1 - d2 / R2);
          // 力的大小看对方的「电荷」：卡片之间推得轻，骨架把卡片推得开
          s.vx -= dx * f * t.q * .5; s.vy -= dy * f * t.q * .5;
          t.vx += dx * f * s.q * .5; t.vy += dy * f * s.q * .5;
        }
      }
    }
    for (const s of S) {
      if (!s.on) continue;
      if (s.kind !== "gap") { s.vx += (s.ax - s.x) * p.anchor * alpha; s.vy += (s.ay - s.y) * p.anchor * alpha; }
      s.vx -= s.x * p.center * alpha; s.vy -= s.y * p.center * alpha;
      if (s.fx != null) { s.x = s.fx; s.y = s.fy; s.vx = s.vy = 0; continue; }
      if (s.kind === "root" && p.anchor > 0) { s.x = 0; s.y = 0; s.vx = s.vy = 0; continue; }
      s.vx *= p.decay; s.vy *= p.decay;
      s.x += s.vx; s.y += s.vy;
    }
    sim.alpha += (sim.alphaTarget - sim.alpha) * .0228;
    return sim.alpha;
  };
  sim.reheat = (a = .5) => { sim.alpha = Math.max(sim.alpha, a); };
  sim.settled = () => sim.alpha < .004 && sim.alphaTarget === 0;
  return sim;
}
