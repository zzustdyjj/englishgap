// GAP 图谱的布局与力模拟，不碰 DOM，浏览器和 node 测试都能用。
// 不管各类多少，整体都是一个圆：
// 1. 圆盘里按向日葵（黄金角）均匀撒点位，点位总数由节点数决定——卡越多圆越大，密度不变；
// 2. 六大类按「自己的节点数 + 最小份额 + 一圈留白」分地盘：带容量的加权分区（容量平衡的 power diagram），
//    每类长成一块从中心往外的连续区域；小类也有一块看得清的地，不会被压成细缝；
// 3. 每类区域里再按分支、叶子递归切开：每个节点占一个点位，节点自己坐在它那一片的中心，卡片围着叶子；
// 4. 力模拟从这些点位出发：大家被拉向自己的点位（骨架引力），近处互相推开，外面一道圆墙，拖一个点邻居会跟着动。
// 种子坐标只由「当前可见的节点」决定，同样的数据永远算出同样的图；多一张卡，各块只轻微挪动。

const GOLDEN = Math.PI * (3 - Math.sqrt(5));
export const SPACING = 11;  // 相邻点位大约 1.8 倍这个距离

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
const centroid = (P) => {
  let x = 0, y = 0;
  for (const p of P) { x += p.x; y += p.y; }
  return P.length ? {x: x / P.length, y: y / P.length} : {x: 0, y: 0};
};

// 把点位分给各类：每类拿到的点数尽量等于它的容量，区域连续、紧凑
function partition(pts, centers, cap) {
  const K = centers.length, owner = new Int32Array(pts.length), b = new Float64Array(K);
  const step = SPACING * SPACING * 1.2;
  let cnt = new Array(K).fill(0);
  const assign = () => {
    cnt = new Array(K).fill(0);
    for (let i = 0; i < pts.length; i++) {
      let best = 0, bestV = Infinity;
      for (let k = 0; k < K; k++) {
        const dx = pts[i].x - centers[k].x, dy = pts[i].y - centers[k].y, v = dx * dx + dy * dy - b[k];
        if (v < bestV) { bestV = v; best = k; }
      }
      owner[i] = best; cnt[best]++;
    }
  };
  for (let it = 0; it < 90; it++) {
    assign();
    if (cnt.every((c, k) => c === cap[k])) break;
    for (let k = 0; k < K; k++) b[k] += (cap[k] - cnt[k]) * step;
    // 前半程顺便把各类的中心挪到自己区域的重心（Lloyd），形状更圆润
    if (it < 45) {
      const sx = new Float64Array(K), sy = new Float64Array(K);
      for (let i = 0; i < pts.length; i++) { sx[owner[i]] += pts[i].x; sy[owner[i]] += pts[i].y; }
      for (let k = 0; k < K; k++) if (cnt[k]) {
        centers[k] = {x: centers[k].x * .5 + sx[k] / cnt[k] * .5, y: centers[k].y * .5 + sy[k] / cnt[k] * .5};
      }
    }
  }
  return {owner, cnt, b};
}

export function seedPositions(nodes, visible) {
  const kids = new Map(), cards = new Map(), pos = {};
  for (const n of nodes) {
    if (!visible.has(n.id) || n.kind === "root") continue;
    const map = n.kind === "gap" ? cards : kids;
    if (!map.has(n.parent)) map.set(n.parent, []);
    map.get(n.parent).push(n);
  }
  // 每个节点（自己 + 下面所有可见节点）要占几个点位
  const need = new Map();
  function measure(n) {
    let s = 1 + (cards.get(n.id) || []).length;
    for (const c of kids.get(n.id) || []) s += measure(c);
    need.set(n.id, s);
    return s;
  }
  pos.root = {x: 0, y: 0};
  const cats = kids.get("root") || [];
  if (!cats.length) return pos;
  cats.forEach(measure);
  const totalNeed = cats.reduce((s, c) => s + need.get(c.id), 0);
  const floor = Math.ceil(totalNeed * .045) + 3;          // 最小份额：小类也有一块地
  const cap = cats.map(c => Math.max(need.get(c.id), floor) + Math.ceil(need.get(c.id) * .1) + 2);  // + 一圈留白
  const N = cap.reduce((a, b) => a + b, 0), R = SPACING * Math.sqrt(N);
  const pts = Array.from({length: N}, (_, i) => {
    const r = SPACING * Math.sqrt(i + .5), a = i * GOLDEN;
    return {x: r * Math.cos(a), y: r * Math.sin(a)};
  });
  // 起点：把圆按容量切成扇形，各类从自己扇形的重心出发
  let start = -Math.PI / 2;
  const centers = cats.map((c, k) => {
    const span = 2 * Math.PI * cap[k] / N, mid = start + span / 2, h = span / 2;
    start += span;
    const rc = h > 1e-6 ? 2 * R * Math.sin(h) / (3 * h) : 0;
    return {x: rc * Math.cos(mid), y: rc * Math.sin(mid)};
  });
  const {owner, b} = partition(pts, centers, cap);
  const region = cats.map(() => []);
  owner.forEach((k, i) => region[k].push(pts[i]));
  // 保底：哪一类分到的点位比它的节点少，就从有富余的邻居那里拿最近的
  for (let k = 0; k < cats.length; k++) {
    while (region[k].length < need.get(cats[k].id)) {
      let best = null, bestV = Infinity;
      for (let j = 0; j < cats.length; j++) {
        if (j === k || region[j].length <= need.get(cats[j].id)) continue;
        region[j].forEach((p, i) => {
          const v = (p.x - centers[k].x) ** 2 + (p.y - centers[k].y) ** 2 - b[k]
            - ((p.x - centers[j].x) ** 2 + (p.y - centers[j].y) ** 2 - b[j]);
          if (v < bestV) { bestV = v; best = [j, i]; }
        });
      }
      if (!best) break;
      region[k].push(region[best[0]].splice(best[1], 1)[0]);
    }
  }
  // 一类里：先取离自己重心最近的那些点位（多出来的留在边上当留白），再一层层切给分支、叶子、卡片
  function split(n, Q) {
    const c = centroid(Q);
    Q.sort((p, q) => (p.x - c.x) ** 2 + (p.y - c.y) ** 2 - ((q.x - c.x) ** 2 + (q.y - c.y) ** 2));
    pos[n.id] = Q[0] || c;                               // 节点自己：坐在它那一片的中心
    const rest = Q.slice(1);
    const gaps = (cards.get(n.id) || []).slice().sort(cardOrder);
    const ch = kids.get(n.id) || [];
    gaps.forEach((g, i) => { pos[g.id] = rest[i] || c; });  // 卡片：由近到远围着叶子，同一段的挨着
    if (!ch.length) return;
    const left = rest.slice(gaps.length);
    // 剩下的按绕中心的角度排好，从朝向圆心的那一侧起切成连续的几块
    const base = Math.atan2(-c.y, -c.x);
    const ang = p => { let a = Math.atan2(p.y - c.y, p.x - c.x) - base; while (a < 0) a += 2 * Math.PI; return a; };
    left.sort((p, q) => ang(p) - ang(q));
    let at = 0;
    for (const child of ch) {
      const m = need.get(child.id);
      split(child, left.slice(at, at + m));
      at += m;
    }
  }
  cats.forEach((c, k) => {
    const cc = centroid(region[k]);
    region[k].sort((p, q) => (p.x - cc.x) ** 2 + (p.y - cc.y) ** 2 - ((q.x - cc.x) ** 2 + (q.y - cc.y) ** 2));
    split(c, region[k].slice(0, need.get(c.id)));
  });
  for (const id in pos) pos[id] = {x: pos[id].x, y: pos[id].y};  // 别和点位共用对象
  pos.__R = R;
  return pos;
}

// 默认的力参数；设置面板里的滑杆是这些值的倍数
export const FORCES = {anchor: .08, repel: 120, link: .5, linkLen: 1, center: .002, decay: .58};

export function createSim(nodes, edges) {
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  const S = nodes.map(n => ({id: n.id, kind: n.kind, x: 0, y: 0, vx: 0, vy: 0, ax: 0, ay: 0, on: false, fx: null, fy: null,
    q: {root: 3, category: 2, branch: 1.4, leaf: 1.1, gap: .5}[n.kind] || 1, deg: 0}));
  const L = edges.map(e => ({a: index.get(e.source), b: index.get(e.target), kind: e.kind, rest: 30}))
    .filter(e => e.a != null && e.b != null);
  for (const e of L) { S[e.a].deg++; S[e.b].deg++; }
  const sim = {nodes: S, links: L, alpha: 1, alphaTarget: 0, params: {...FORCES}, index, wall: Infinity};

  // 换了可见集合：新出现的点从父节点（或种子）的位置长出来，已有的点留在原地，再由力拉到新种子
  sim.setSeeds = (seeds, visible, parentOf) => {
    sim.wall = seeds.__R ? seeds.__R + SPACING * 2 : Infinity;  // 圆墙：比点位撒到的最外圈再宽一点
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

  const grid = new Map(), CELL = 42;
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
      // 拉回自己的点位：骨架拉得紧，卡片松一点（拖动时能跟着叶子走）
      const pull = p.anchor * alpha * (s.kind === "gap" ? .6 : 1);
      s.vx += (s.ax - s.x) * pull; s.vy += (s.ay - s.y) * pull;
      s.vx -= s.x * p.center * alpha; s.vy -= s.y * p.center * alpha;
      // 圆墙：出了圆就往回推
      const r = Math.hypot(s.x, s.y);
      if (r > sim.wall) { const f = (r - sim.wall) / r * .3; s.vx -= s.x * f; s.vy -= s.y * f; }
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
