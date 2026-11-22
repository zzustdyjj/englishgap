// GAP 图谱：Canvas 自绘 + 力模拟，手感照着 Obsidian 的关系图做。
// 单指拖画布、双指缩放、拖节点邻居会跟着走；点一下高亮它和邻居，别的变暗；
// 标签按缩放渐显，字号在屏幕上固定，互相挡住的只画重要的那个。
// 右下 ⚙ 打开设置：显示什么、外观、力的大小、生长回放，都存在本机。
import {visibleIds, seedPositions, createSim, FORCES} from "./gap-graph-layout.js?v=obs1";

const CATS = ["单词", "表达", "语法", "语音", "语篇", "语用"];
const PALETTE = {
  dark: ["#f6c77a", "#f0955a", "#e7839b", "#c68ada", "#8fa5f3", "#57cbbb"],
  light: ["#a5761f", "#b45a28", "#b4425f", "#8648a0", "#4d68af", "#23807a"],
};
const DEFAULTS = {full: false, cards: true, episodes: false, color: "category",
  nodeSize: 1, linkWidth: 1, textFade: 1, anchor: 1, repel: 1, link: 1, linkLen: 1};
const SETTINGS_KEY = "gap-graph-settings";
// 半径（世界坐标）和缩到很小时在屏幕上至少多大（像素）
const BASE = {root: 9, category: 7, branch: 4.2, leaf: 3.2, gap: 2.4};
const MIN_PX = {root: 7, category: 5.5, branch: 2.4, leaf: 2, gap: 1.7};
// 标签从哪个缩放开始出现
const SHOW_AT = {root: 0, category: 0, branch2: .42, branch: .85, leaf: 1, gap: 1.7, gapLong: 2.9};

function loadSettings() {
  try { return {...DEFAULTS, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}")}; } catch { return {...DEFAULTS}; }
}
function saveSettings(s) { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(s)); } catch {} }
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const ease = t => 1 - Math.pow(1 - t, 3);

export function createGapMap(host, graph, options) {
  const area = host.parentElement, info = area.querySelector(".gm-info");
  const life = new AbortController(), on = {signal: life.signal};
  const canvas = document.createElement("canvas");
  canvas.className = "gm-canvas";
  host.replaceChildren(canvas);
  const ctx = canvas.getContext("2d");

  // ---------- 数据 ----------
  const nodes = graph.nodes, byId = new Map(nodes.map(n => [n.id, n]));
  const children = new Map(), episodes = new Map(), adj = new Map(nodes.map(n => [n.id, new Set()]));
  for (const n of nodes) {
    if (n.parent) { if (!children.has(n.parent)) children.set(n.parent, []); children.get(n.parent).push(n); }
    if (n.kind === "gap" && n.episode) { if (!episodes.has(n.episode)) episodes.set(n.episode, []); episodes.get(n.episode).push(n); }
  }
  for (const e of graph.edges) { adj.get(e.source)?.add(e.target); adj.get(e.target)?.add(e.source); }
  const pathOf = n => { const out = []; for (let p = n; p && p.kind !== "root"; p = byId.get(p.parent)) if (p.kind !== "gap") out.unshift(p.label); return out; };
  const days = [...new Set(nodes.filter(n => n.kind === "gap" && n.day).map(n => n.day))].sort();

  const sim = createSim(nodes, graph.edges);
  const S = sim.nodes, idx = sim.index;
  const P = id => S[idx.get(id)];

  let settings = loadSettings();
  let visible = new Set(), until = null;
  function applyForces() {
    const p = sim.params;
    p.anchor = FORCES.anchor * settings.anchor; p.repel = FORCES.repel * settings.repel;
    p.link = FORCES.link * settings.link; p.linkLen = FORCES.linkLen * settings.linkLen;
  }
  function relayout(first = false) {
    visible = visibleIds(nodes, {full: settings.full, cards: settings.cards, until});
    // 种子按最终的全集来排（回放时也一样），GAP 一张张长出来时骨架不跳
    const seedSet = until ? visibleIds(nodes, {full: settings.full, cards: settings.cards}) : visible;
    sim.setSeeds(seedPositions(nodes, seedSet), visible, id => byId.get(id)?.parent);
    if (first) { sim.place(); sim.alpha = .25; } else sim.reheat(.5);
    wake();
  }
  applyForces();

  // ---------- 视图与主题 ----------
  let W = 0, H = 0, dpr = 1, touched = false;
  const view = {x: 0, y: 0, k: .3};
  let anim = null, fling = null;
  let theme = {};
  function readTheme() {
    const css = getComputedStyle(area);
    const bg = css.getPropertyValue("--iris-bg").trim() || "#0e0c12";
    const light = /^#?f|^#[c-e]/i.test(bg) || document.documentElement.dataset.theme === "light";
    theme = {bg, fg: css.getPropertyValue("--iris-fg").trim() || "#eee", muted: css.getPropertyValue("--iris-muted").trim(),
      err: css.getPropertyValue("--iris-c2").trim() || "#ff6b5a", light, colors: PALETTE[light ? "light" : "dark"]};
    wake();
  }
  const colorOf = n => { const i = CATS.indexOf(n.category); return i < 0 ? theme.muted : theme.colors[i]; };
  function resize() {
    const r = host.getBoundingClientRect();
    dpr = Math.min(devicePixelRatio || 1, 2.5);
    const changed = r.width !== W || r.height !== H;
    W = r.width; H = r.height;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    canvas.style.width = W + "px"; canvas.style.height = H + "px";
    // 用户还没动过画布：尺寸一变（页面高度刚调好、转屏）就重新装满屏幕
    if (changed && W && !touched) fitTo(selected ? focus : filter.lit, false);
    wake();
  }
  const toScreen = (x, y) => [x * view.k + view.x, y * view.k + view.y];
  const toWorld = (sx, sy) => [(sx - view.x) / view.k, (sy - view.y) / view.k];
  function radiusPx(n) {
    const base = n.kind === "branch" && n.depth > 2 ? BASE.branch * .82 : BASE[n.kind];
    let r = base * settings.nodeSize;
    if (n.kind === "gap") r *= 1 + .14 * Math.min(n.encounters || 1, 5) - (n.role === "side" ? .18 : 0);
    if (n.kind === "category") r *= 1 + Math.min(Math.sqrt(n.count) / 9, .8);
    // 放大时节点只缓慢变大（k 的 0.35 次方），不会胀成大圆饼
    const k = view.k, scale = k <= 1 ? k : Math.pow(k, .35);
    return Math.max(r * scale, MIN_PX[n.kind] * Math.sqrt(settings.nodeSize));
  }

  // ---------- 聚焦与筛选 ----------
  let selected = null, focus = null, filter = {active: false, ids: new Set(), lit: null};
  function focusSet(n) {
    const set = new Set([n.id]);
    for (let p = byId.get(n.parent); p; p = byId.get(p.parent)) set.add(p.id);
    if (n.kind === "gap") {
      for (const peer of episodes.get(n.episode) || []) set.add(peer.id);
      for (const id of adj.get(n.id)) set.add(id);
    } else {
      const walk = m => { set.add(m.id); for (const c of children.get(m.id) || []) walk(c); };
      walk(n);
    }
    return set;
  }
  function litFromFilter() {
    if (!filter.active) return null;
    const lit = new Set();
    for (const n of nodes) {
      if (n.kind !== "gap" || !filter.ids.has(n.gap_id)) continue;
      for (let p = n; p; p = byId.get(p.parent)) lit.add(p.id);
    }
    return lit;
  }
  const isLit = id => focus ? focus.has(id) : !filter.lit || filter.lit.has(id);

  // ---------- 画 ----------
  const labelCache = new Map();
  const measure = document.createElement("canvas").getContext("2d");
  function wrap(text, font, max, lines = 2) {
    const key = font + "|" + max + "|" + text;
    if (labelCache.has(key)) return labelCache.get(key);
    measure.font = font;
    const out = [""];
    for (const ch of text.replace(/\s+/g, " ").trim()) {
      const i = out.length - 1;
      if (measure.measureText(out[i] + ch).width > max) {
        if (out.length === lines) { out[i] = out[i].replace(/.$/, "…"); break; }
        out.push(ch.trimStart());
      } else out[i] += ch;
    }
    const res = {lines: out, width: Math.max(...out.map(l => measure.measureText(l).width))};
    labelCache.set(key, res);
    return res;
  }
  function labelFor(n, k) {
    const f = settings.textFade;
    const at = n.kind === "branch" ? (n.depth === 2 ? SHOW_AT.branch2 : SHOW_AT.branch) : SHOW_AT[n.kind];
    const forced = focus && focus.has(n.id) && (n.kind !== "gap" || focus.size < 40);
    let fade = at === 0 ? 1 : clamp((k - at * f) / (at * f * .35), 0, 1);
    if (forced) fade = 1;
    if (!fade) return null;
    if (n.kind === "gap") {
      const long = forced && n.id === selected?.id || k >= SHOW_AT.gapLong * f;
      return {text: long ? n.label : n.short || n.label, size: 11.5, weight: 400, fade, long};
    }
    if (n.kind === "root") return {text: n.label, size: 15, weight: 650, fade};
    if (n.kind === "category") return {text: n.label + (n.count ? " " + n.count : ""), size: 13.5, weight: 620, fade};
    return {text: n.label, size: n.kind === "leaf" ? 11.5 : 12, weight: n.kind === "leaf" ? 400 : 520, fade};
  }
  const PRIORITY = {root: 0, category: 1, branch: 2, leaf: 4, gap: 5};

  function draw() {
    const k = view.k, lw = settings.linkWidth;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = theme.bg; ctx.fillRect(0, 0, W, H);
    ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * view.x, dpr * view.y);
    const dimAlpha = theme.light ? .1 : .08;
    // 连线：先画暗的，再画亮的
    for (const pass of [false, true]) {
      for (const kind of ["tree", "attach", "same_episode"]) {
        if (kind === "same_episode" && !settings.episodes && selected?.kind !== "gap") continue;
        const base = kind === "tree" ? (theme.light ? .26 : .2) : kind === "attach" ? .34 : .5;
        ctx.lineWidth = (kind === "tree" ? 1 : .8) * lw / k;
        ctx.setLineDash(kind === "same_episode" ? [3 / k, 3 / k] : []);
        if (kind === "tree") {
          ctx.strokeStyle = theme.fg; ctx.globalAlpha = pass ? base : base * dimAlpha * 3;
          ctx.beginPath();
          for (const e of sim.links) {
            if (e.kind !== kind) continue;
            const a = S[e.a], b = S[e.b];
            if (!a.on || !b.on || (isLit(a.id) && isLit(b.id)) !== pass) continue;
            ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y);
          }
          ctx.stroke();
        } else {
          // 卡片连线按大类上色
          const groups = new Map();
          for (const e of sim.links) {
            if (e.kind !== kind) continue;
            const a = S[e.a], b = S[e.b];
            if (!a.on || !b.on || (isLit(a.id) && isLit(b.id)) !== pass) continue;
            if (kind === "same_episode" && !settings.episodes && !pass) continue;
            const c = colorOf(byId.get(b.id));
            if (!groups.has(c)) groups.set(c, []);
            groups.get(c).push(a, b);
          }
          ctx.globalAlpha = pass ? base : base * dimAlpha * 2;
          for (const [c, pts] of groups) {
            ctx.strokeStyle = c; ctx.beginPath();
            for (let i = 0; i < pts.length; i += 2) { ctx.moveTo(pts[i].x, pts[i].y); ctx.lineTo(pts[i + 1].x, pts[i + 1].y); }
            ctx.stroke();
          }
        }
      }
    }
    ctx.setLineDash([]);
    // 节点
    const [wx0, wy0] = toWorld(-20, -20), [wx1, wy1] = toWorld(W + 20, H + 20);
    const memory = settings.color === "memory";
    for (const pass of [false, true]) {
      for (const s of S) {
        if (!s.on || s.x < wx0 || s.x > wx1 || s.y < wy0 || s.y > wy1) continue;
        const n = byId.get(s.id), lit = isLit(s.id);
        if (lit !== pass) continue;
        const r = radiusPx(n) / k;
        let color = n.kind === "root" ? theme.fg : colorOf(n), alpha = lit ? 1 : dimAlpha * 2.2;
        if (n.kind === "gap" && memory) {
          // 记忆着色：常忘的亮、带光晕；稳了的淡下去
          const weak = n.lapses >= 2;
          const fresh = 1 - clamp((n.stability || 0) / 30, 0, 1);
          alpha *= weak ? 1 : .3 + .6 * fresh;
          if (weak && lit) { ctx.globalAlpha = .22; ctx.fillStyle = theme.err; ctx.beginPath(); ctx.arc(s.x, s.y, r * 2.6, 0, 7); ctx.fill(); }
          if (weak) color = theme.err;
        }
        ctx.globalAlpha = alpha;
        ctx.beginPath(); ctx.arc(s.x, s.y, r, 0, 7);
        if (n.kind === "leaf" && !n.count) {
          ctx.lineWidth = 1 / k; ctx.strokeStyle = color; ctx.globalAlpha = alpha * .55; ctx.stroke();
        } else {
          ctx.fillStyle = color; ctx.fill();
          if (n.kind === "branch" || n.kind === "leaf") { ctx.globalAlpha = alpha * .35; ctx.fillStyle = theme.bg; ctx.beginPath(); ctx.arc(s.x, s.y, r * .45, 0, 7); ctx.fill(); }
        }
        if (n.role === "error" && !memory) { ctx.globalAlpha = alpha; ctx.lineWidth = 1.2 / k; ctx.strokeStyle = theme.err; ctx.beginPath(); ctx.arc(s.x, s.y, r + 1.4 / k, 0, 7); ctx.stroke(); }
        if (n.id === selected?.id) { ctx.globalAlpha = 1; ctx.lineWidth = 2 / k; ctx.strokeStyle = theme.fg; ctx.beginPath(); ctx.arc(s.x, s.y, r + 3.5 / k, 0, 7); ctx.stroke(); }
      }
    }
    // 标签：屏幕坐标里画，按重要程度排队，挡住的跳过
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const cand = [];
    for (const s of S) {
      if (!s.on) continue;
      const n = byId.get(s.id);
      if (!isLit(s.id) && focus) continue;
      const [sx, sy] = toScreen(s.x, s.y);
      if (sx < -150 || sx > W + 150 || sy < -40 || sy > H + 40) continue;
      const lab = labelFor(n, k);
      if (!lab) continue;
      let pri = PRIORITY[n.kind] + (n.kind === "branch" ? n.depth * .4 : 0) - (n.kind === "gap" ? Math.min(n.encounters || 1, 5) * .05 : 0);
      if (n.id === selected?.id) pri = -2; else if (focus?.has(n.id)) pri -= 1.5;
      cand.push({n, sx, sy, lab, pri, r: radiusPx(n)});
    }
    cand.sort((a, b) => a.pri - b.pri);
    const placed = [];
    const hits = (x0, y0, x1, y1) => placed.some(b => x0 < b[2] && x1 > b[0] && y0 < b[3] && y1 > b[1]);
    let count = 0;
    ctx.textAlign = "center"; ctx.textBaseline = "top"; ctx.lineJoin = "round";
    for (const c of cand) {
      if (count > 240) break;
      const {lab, n} = c, font = `${lab.weight} ${lab.size}px system-ui, -apple-system, "PingFang SC", sans-serif`;
      const w = wrap(lab.text, font, lab.long ? 180 : 150, lab.long ? 3 : 1);
      const h = w.lines.length * (lab.size + 3);
      let x = c.sx, y = c.sy + c.r + 3;
      // 选中的卡：长标签放到点的上方，下面留给它的叶子和同段的卡
      if (n.id === selected?.id && n.kind === "gap") y = c.sy - c.r - 5 - h;
      // 缩得很小时，大类的字放在点的外侧
      if (n.kind === "category" && view.k < .5) {
        const s = P(n.id), a = Math.atan2(s.y, s.x);
        x = c.sx + Math.cos(a) * (c.r + 8 + w.width / 2); y = c.sy + Math.sin(a) * (c.r + 10) - h / 2;
      }
      const box = [x - w.width / 2 - 2, y - 1, x + w.width / 2 + 2, y + h];
      if (n.kind !== "root" && n.kind !== "category" && hits(...box)) continue;
      placed.push(box); count++;
      ctx.font = font;
      ctx.globalAlpha = lab.fade * (isLit(n.id) ? 1 : .35);
      w.lines.forEach((line, i) => {
        const ly = y + i * (lab.size + 3);
        ctx.lineWidth = 3; ctx.strokeStyle = theme.bg; ctx.strokeText(line, x, ly);
        ctx.fillStyle = n.kind === "gap" || n.kind === "leaf" ? theme.fg : n.kind === "root" ? theme.fg : colorOf(n);
        if (n.kind === "branch" && !theme.light) ctx.fillStyle = theme.fg;
        ctx.fillText(line, x, ly);
      });
    }
    ctx.globalAlpha = 1;
  }

  // ---------- 循环：力模拟、镜头动画、惯性，都静下来就停 ----------
  let raf = 0, dirty = true, disposed = false;
  function wake() { dirty = true; if (!raf && !disposed) raf = requestAnimationFrame(frame); }
  function frame(t) {
    raf = 0;
    let busy = false;
    if (!sim.settled()) { sim.tick(); busy = true; }
    if (anim) {
      const p = clamp((t - anim.t0) / anim.ms, 0, 1), e = ease(p);
      view.k = anim.from.k * Math.pow(anim.to.k / anim.from.k, e);
      // 屏幕中心对着的世界点沿直线移动
      const cx = anim.from.cx + (anim.to.cx - anim.from.cx) * e, cy = anim.from.cy + (anim.to.cy - anim.from.cy) * e;
      view.x = W / 2 - cx * view.k; view.y = H / 2 - cy * view.k;
      if (p >= 1) anim = null;
      busy = true;
    }
    if (fling) {
      view.x += fling.vx * 16; view.y += fling.vy * 16;
      fling.vx *= .92; fling.vy *= .92;
      if (Math.hypot(fling.vx, fling.vy) < .02) fling = null;
      busy = true;
    }
    if (busy || dirty) { draw(); dirty = false; }
    if (busy) raf = requestAnimationFrame(frame);
  }
  function animateTo(cx, cy, k, ms = 520) {
    const from = {k: view.k, cx: (W / 2 - view.x) / view.k, cy: (H / 2 - view.y) / view.k};
    anim = {from, to: {k: clamp(k, .05, 8), cx, cy}, t0: performance.now(), ms};
    fling = null; wake();
  }
  // 让一组节点刚好装进屏幕；底部给信息条和按钮留位置
  function fitTo(ids, animate = true, maxK = 2.2) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const s of S) {
      if (!s.on || ids && !ids.has(s.id)) continue;
      // 用种子坐标：力模拟还没停时也能对准最后的位置
      const x = s.ax || s.x, y = s.ay || s.y;
      x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
    }
    if (!isFinite(x0) || !W) return;
    const padX = 46, padTop = 30, padBottom = info.hidden ? 70 : 120;
    const k = clamp(Math.min((W - padX * 2) / Math.max(x1 - x0, 1), (H - padTop - padBottom) / Math.max(y1 - y0, 1)), .05, maxK);
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2 + (padBottom - padTop) / 2 / k;
    if (animate) animateTo(cx, cy, k);
    else { view.k = k; view.x = W / 2 - cx * k; view.y = H / 2 - cy * k; wake(); }
  }
  function zoomAt(factor, sx = W / 2, sy = H / 2) {
    const k = clamp(view.k * factor, .05, 8), f = k / view.k;
    view.x = sx - (sx - view.x) * f; view.y = sy - (sy - view.y) * f; view.k = k;
    anim = null; wake();
  }

  // ---------- 信息条 ----------
  const infoTitle = info.querySelector("strong"), infoSub = info.querySelector("small"), infoBtn = info.querySelector("button");
  function showInfo(n) {
    if (n.kind === "gap") {
      infoTitle.textContent = n.label;
      infoSub.textContent = [n.day && `${+n.day.slice(5, 7)}月${+n.day.slice(8)}日`, n.direction, pathOf(byId.get(n.leaf)).join(" › ")].filter(Boolean).join("　");
      infoBtn.textContent = "打开卡片 ›";
    } else {
      infoTitle.textContent = pathOf(n).join(" · ") + " · " + n.count + " 张";
      infoSub.textContent = n.example || "";
      infoBtn.textContent = n.count ? "在列表中查看 ›" : "";
    }
    infoBtn.hidden = !infoBtn.textContent;
    info.hidden = false;
  }
  infoBtn.addEventListener("click", () => {
    if (!selected) return;
    if (selected.kind === "gap") { options.openCard(selected); return; }
    const ids = [];
    const walk = m => { if (m.kind === "gap") ids.push(m.gap_id); for (const c of children.get(m.id) || []) walk(c); };
    walk(selected);
    options.showList({...selected, id: pathOf(selected).join(" · ")}, ids);
  }, on);

  function select(n) {
    if (!n || n.kind === "root") { clearSelection(); fitTo(null); return; }
    if (selected?.id === n.id && n.kind === "gap") { options.openCard(n); return; }
    selected = n; focus = focusSet(n);
    showInfo(n);
    if (n.kind === "gap") {
      const s = P(n.id), k = Math.max(view.k, 1.9);
      animateTo(s.x, s.y + 40 / k, k, 420);
    } else fitTo(focus, true, 2.6);
    wake();
  }
  function clearSelection() { selected = null; focus = null; info.hidden = true; wake(); }

  // ---------- 手势 ----------
  const pts = new Map();
  let gesture = null, lastTap = 0;
  function hitTest(sx, sy) {
    let best = null, bestD = Infinity;
    for (const s of S) {
      if (!s.on) continue;
      const n = byId.get(s.id);
      if (focus && !focus.has(s.id)) continue;
      const [x, y] = toScreen(s.x, s.y), d = Math.hypot(x - sx, y - sy), reach = Math.max(radiusPx(n) + 6, 14);
      if (d < reach && d - (n.kind === "gap" ? 2 : 0) < bestD) { best = n; bestD = d; }
    }
    if (!best && focus) {  // 聚焦时也能点到变暗的点，直接换焦点
      for (const s of S) {
        if (!s.on) continue;
        const [x, y] = toScreen(s.x, s.y), d = Math.hypot(x - sx, y - sy);
        if (d < 12 && d < bestD) { best = byId.get(s.id); bestD = d; }
      }
    }
    return best;
  }
  const local = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  canvas.addEventListener("pointerdown", e => {
    canvas.setPointerCapture(e.pointerId);
    const [x, y] = local(e);
    pts.set(e.pointerId, {x, y});
    anim = null; fling = null; touched = true;
    if (pts.size === 1) {
      const hit = hitTest(x, y);
      gesture = {type: "one", x0: x, y0: y, t0: performance.now(), node: hit, moved: false, vx: 0, vy: 0, lx: x, ly: y, lt: performance.now(), vx0: view.x, vy0: view.y};
    } else if (pts.size === 2) {
      if (gesture?.dragging) release();
      const [a, b] = [...pts.values()];
      gesture = {type: "pinch", d0: Math.hypot(a.x - b.x, a.y - b.y), k0: view.k,
        w: toWorld((a.x + b.x) / 2, (a.y + b.y) / 2)};
    }
  }, on);
  canvas.addEventListener("pointermove", e => {
    if (!pts.has(e.pointerId)) return;
    const [x, y] = local(e);
    pts.set(e.pointerId, {x, y});
    const g = gesture;
    if (!g) return;
    if (g.type === "pinch" && pts.size >= 2) {
      const [a, b] = [...pts.values()];
      const k = clamp(g.k0 * Math.hypot(a.x - b.x, a.y - b.y) / Math.max(g.d0, 1), .05, 8);
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      view.k = k; view.x = mx - g.w[0] * k; view.y = my - g.w[1] * k;
      wake(); return;
    }
    if (g.type !== "one") return;
    if (!g.moved && Math.hypot(x - g.x0, y - g.y0) < 7) return;
    g.moved = true;
    const now = performance.now(), dt = Math.max(now - g.lt, 1);
    g.vx = (x - g.lx) / dt; g.vy = (y - g.ly) / dt; g.lx = x; g.ly = y; g.lt = now;
    if (g.node && g.node.kind !== "root") {
      // 拖节点：钉在手指下，邻居被连线拽着走
      const s = P(g.node.id), [wx, wy] = toWorld(x, y);
      s.fx = wx; s.fy = wy; g.dragging = true;
      sim.alphaTarget = .25; sim.reheat(.25); wake();
    } else {
      view.x = g.vx0 + (x - g.x0); view.y = g.vy0 + (y - g.y0); wake();
    }
  }, on);
  function release() {
    const g = gesture;
    if (g?.dragging) { const s = P(g.node.id); s.fx = s.fy = null; sim.alphaTarget = 0; wake(); }
  }
  function up(e) {
    if (!pts.has(e.pointerId)) return;
    pts.delete(e.pointerId);
    const g = gesture;
    if (g?.type === "pinch") { if (pts.size === 0) gesture = null; else gesture = {type: "none"}; return; }
    if (!g || g.type !== "one") { if (!pts.size) gesture = null; return; }
    release();
    gesture = null;
    if (e.type === "pointercancel") return;
    const [x, y] = local(e);
    if (!g.moved && performance.now() - g.t0 < 450) {
      if (g.node) select(g.node);
      else {
        const now = performance.now();
        if (now - lastTap < 320) { zoomAt(2, x, y); lastTap = 0; }
        else { lastTap = now; if (selected) clearSelection(); }
      }
    } else if (!g.dragging && performance.now() - g.lt < 80 && Math.hypot(g.vx, g.vy) > .25) {
      fling = {vx: g.vx, vy: g.vy}; wake();
    }
  }
  canvas.addEventListener("pointerup", up, on);
  canvas.addEventListener("pointercancel", up, on);
  canvas.addEventListener("wheel", e => {
    e.preventDefault(); touched = true;
    const [x, y] = local(e);
    zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0016)), x, y);
  }, {passive: false, signal: life.signal});

  area.querySelector('[data-map-action="fit"]').addEventListener("click", () => { clearSelection(); fitTo(filter.lit); }, on);
  area.querySelector('[data-map-action="plus"]').addEventListener("click", () => animateTo((W / 2 - view.x) / view.k, (H / 2 - view.y) / view.k, view.k * 1.7, 260), on);
  area.querySelector('[data-map-action="minus"]').addEventListener("click", () => animateTo((W / 2 - view.x) / view.k, (H / 2 - view.y) / view.k, view.k / 1.7, 260), on);

  // ---------- 设置面板 ----------
  const panel = document.createElement("div");
  panel.className = "gm-panel"; panel.hidden = true;
  const el = (tag, attrs = {}, ...kids) => { const x = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) if (k.startsWith("on")) x.addEventListener(k.slice(2), v, on); else if (v != null) x.setAttribute(k, v); x.append(...kids); return x; };
  const toggles = [["full", "完整分类骨架", "没有卡的分支也画出来"], ["cards", "GAP 卡片"], ["episodes", "一直显示同段连线", "关掉时，选中卡片才显示"]];
  const sliders = {
    外观: [["nodeSize", "节点大小", .5, 2.2], ["linkWidth", "连线粗细", .3, 3], ["textFade", "标签出现", .4, 2.5, "早", "晚"]],
    力: [["anchor", "骨架引力", 0, 3], ["repel", "排斥力", 0, 4], ["link", "连线力", .1, 3], ["linkLen", "连线长度", .4, 3]],
  };
  function buildPanel() {
    const rows = [el("header", {}, el("b", {}, "图谱设置"), el("button", {type: "button", class: "gm-x", "aria-label": "关闭", onclick: closePanel}, "×"))];
    const shown = el("section", {}, el("h4", {}, "显示"));
    for (const [key, label, hint] of toggles) {
      const box = el("input", {type: "checkbox", role: "switch", onchange: e => set(key, e.target.checked)});
      box.checked = settings[key];
      shown.append(el("label", {class: "gm-row"}, el("span", {}, label, hint ? el("small", {}, hint) : ""), box));
    }
    const seg = el("div", {class: "gm-seg"});
    for (const [v, label] of [["category", "按大类"], ["memory", "按记忆"]]) {
      seg.append(el("button", {type: "button", "aria-pressed": String(settings.color === v), onclick: () => set("color", v)}, label));
    }
    shown.append(el("div", {class: "gm-row"}, el("span", {}, "着色", el("small", {}, "按记忆：常忘的红亮，记牢的变淡")), seg));
    rows.push(shown);
    for (const [title, list] of Object.entries(sliders)) {
      const sec = el("section", {}, el("h4", {}, title));
      for (const [key, label, min, max, lo, hi] of list) {
        const input = el("input", {type: "range", min, max, step: .05, oninput: e => set(key, +e.target.value, false), onchange: () => saveSettings(settings)});
        input.value = settings[key];
        sec.append(el("label", {class: "gm-slider"}, el("span", {}, label, lo ? el("small", {}, lo + " — " + hi) : ""), input));
      }
      rows.push(sec);
    }
    rows.push(el("footer", {},
      el("button", {type: "button", class: "gm-play", onclick: () => { closePanel(); play(); }, disabled: days.length < 2 ? "" : null}, "▶ 生长回放"),
      el("button", {type: "button", onclick: () => { settings = {...DEFAULTS}; saveSettings(settings); applyForces(); relayout(); buildPanel(); fitTo(null); }}, "恢复默认")));
    panel.replaceChildren(...rows);
  }
  function set(key, value, save = true) {
    settings[key] = value;
    if (save) saveSettings(settings);
    if (key === "full" || key === "cards") { clearSelection(); relayout(); setTimeout(() => fitTo(null), 60); }
    else if (key in FORCES || key === "anchor") { applyForces(); sim.reheat(.45); }
    if (key === "color") buildPanel();
    labelCache.clear(); wake();
  }
  function openPanel() { buildPanel(); panel.hidden = false; }
  function closePanel() { if (panel.hidden) return false; panel.hidden = true; return true; }
  area.append(panel);
  area.querySelector('[data-map-action="settings"]')?.addEventListener("click", () => panel.hidden ? openPanel() : closePanel(), on);

  // ---------- 生长回放：一天一天长出来 ----------
  const chip = el("button", {type: "button", class: "gm-chip", hidden: ""});
  area.append(chip);
  let playing = 0;
  function play() {
    if (playing || days.length < 2) return;
    clearSelection();
    let i = 0;
    until = days[0]; relayout(); fitTo(null);
    const step = () => {
      const day = days[i], n = nodes.filter(x => x.kind === "gap" && x.day <= day).length;
      chip.textContent = `${+day.slice(5, 7)}月${+day.slice(8)}日 · ${n} 张　■`;
      until = day; relayout();
      i++;
      if (i < days.length) playing = setTimeout(step, clamp(9000 / days.length, 260, 700));
      else playing = setTimeout(stop, 1400);
    };
    chip.hidden = false; step();
  }
  function stop() { clearTimeout(playing); playing = 0; chip.hidden = true; if (until) { until = null; relayout(); } }
  chip.addEventListener("click", stop, on);

  // ---------- 生命周期 ----------
  const page = area.closest("#page-gaps");
  const sizePage = () => { if (page) page.style.height = `calc(100dvh - ${Math.max(0, page.getBoundingClientRect().top)}px)`; };
  sizePage();
  addEventListener("resize", sizePage, on);
  const ro = new ResizeObserver(resize); ro.observe(host);
  const mo = new MutationObserver(readTheme); mo.observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", readTheme, on);
  readTheme();
  relayout(true);
  resize();
  requestAnimationFrame(() => options.loaded?.());

  return {
    update(ids, category, day, query) {
      const was = filter.active, key = [category, day, query].join("|"), changed = key !== filter.key;
      filter = {active: !!(category || day || query), ids: new Set(ids), key};
      filter.lit = litFromFilter();
      clearSelection();
      if (!changed) return;
      if (filter.active) fitTo(filter.lit && filter.lit.size > 1 ? filter.lit : null);
      else if (was) fitTo(null);
    },
    setFull(value) { if (settings.full !== !!value) set("full", !!value); },
    openSettings: openPanel,
    screenOf(id) { const s = P(id); return s?.on ? toScreen(s.x, s.y) : null; },  // 界面检查脚本用
    closePanel: () => closePanel() || (selected ? (clearSelection(), true) : false),
    destroy() {
      disposed = true; stop(); cancelAnimationFrame(raf); life.abort(); ro.disconnect(); mo.disconnect();
      if (page) page.style.height = "";
      panel.remove(); chip.remove(); canvas.remove(); info.hidden = true;
    },
  };
}
