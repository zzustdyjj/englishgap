// GAP 视图：整屏的一层（GAP 库往左划、或右上「视图」进来），两种形态——图谱和土星近景，右上角一个按钮来回切。
// 两种形态共用：右上日历（点一天只亮那天）、底部六类图例（点一类只亮这一类）、顶部一行当前筛选。
// 左上角跟着形态变：图谱是参数设置，土星是小眼睛（隐藏文字，只看土星）。
// 图谱：Canvas 自绘 + 力模拟，手感照着 Obsidian 的关系图做。单指拖画布、双指缩放、拖节点邻居会跟着走；
// 点一下高亮它和邻居，别的变暗。画布有边界：图的边缘最多拖到屏幕中线，再往外有弹力，松手弹回。
// 土星近景在 iframe 里（app.js 管装载），这里只通过 options.saturn 告诉它显隐和筛选。
import {visibleIds, seedPositions, createSim, FORCES} from "./gap-graph-layout.js?v=view1";

const CATS = ["单词", "表达", "语法", "语音", "语篇", "语用"];
// 六类彼此拉开色相：黄、红、蓝、紫、绿、青
const PALETTE = {
  dark: ["#f5c542", "#ff6e6e", "#4c9bff", "#b07cff", "#7bd148", "#2ccfd8"],
  light: ["#b98500", "#d6403c", "#2f6fdb", "#7e4fd6", "#3f9a2c", "#0e98a6"],
};
const DEFAULTS = {full: false, cards: true, episodes: false, color: "category",
  nodeSize: 1, linkWidth: 1, textFade: 1, anchor: 1, repel: 1, link: 1, linkLen: 1};
const SETTINGS_KEY = "gap-graph-settings", MODE_KEY = "gap-view-mode";
// 土星近景的环是画好的图，颜色固定：土星形态下图例用它的颜色
const SATURN_COLORS = ["#f6c77a", "#f0955a", "#e0607a", "#b65cc0", "#6f86e6", "#3fbfb2"];
const BASE = {category: 7, branch: 4.2, leaf: 3.2, gap: 2.4};
const MIN_PX = {category: 5.5, branch: 2.4, leaf: 2, gap: 1.7};
// 标签从「整张图装满屏幕」的几倍开始出现：图多大都一样的节奏
const SHOW_AT = {branch2: 1.5, branch: 2.6, leaf: 3.2, gap: 5.5, gapLong: 9.5};
// 边界（和相册看大图一个手感）：最小缩到整张图正好装满屏幕；装得下时拖不动；放大以后最远拖到图的边缘碰到屏幕边缘。
// 出界只给一小段橡皮筋，松手贴回去，整张图永远在屏幕里
const PAD = 28;
const ICONS = {
  menu: `<svg viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>`,
  cal: '<svg viewBox="0 0 24 24"><rect x="3.5" y="5" width="17" height="15" rx="2.5"/><path d="M3.5 9.5h17M8 3v4M16 3v4"/></svg>',
  graph: '<svg viewBox="0 0 24 24"><circle cx="6" cy="7" r="2"/><circle cx="18" cy="6" r="2"/><circle cx="12" cy="17" r="2.4"/><path d="M7.8 7.6l2.9 7.3M16.6 7.4l-3.4 7.5M8 7h8"/></svg>',
  saturn: '<svg viewBox="0 0 24 24"><ellipse cx="12" cy="12" rx="10" ry="3.6" transform="rotate(-24 12 12)"/><circle cx="12" cy="12" r="4.2"/></svg>',
  tune: '<svg viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/></svg>',
  eye: '<svg viewBox="0 0 24 24"><path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="2.6"/><path class="slash" d="M4 4l16 16"/></svg>',
};

function loadSettings() {
  try { return {...DEFAULTS, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}")}; } catch { return {...DEFAULTS}; }
}
function saveSettings(s) { try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(s)); } catch {} }
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const ease = t => 1 - Math.pow(1 - t, 3);
const rgb = c => c.startsWith("#") ? [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16)) : (c.match(/\d+(\.\d+)?/g) || [0, 0, 0]).slice(0, 3).map(Number);
const mix = (a, b, t) => { const x = rgb(a), y = rgb(b); return `rgb(${x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(",")})`; };
const dayText = d => `${+d.slice(5, 7)}月${+d.slice(8, 10)}日`;
// 橡皮筋：越过边界越拉越费劲（和 iOS 列表拉到头一个手感）
const rubber = (over, dim) => (1 - 1 / (over * .55 / dim + 1)) * dim;
const soft = (v, lo, hi, dim) => v < lo ? lo - rubber(lo - v, dim) : v > hi ? hi + rubber(v - hi, dim) : v;

export function createGapMap(root, graph, options) {
  const life = new AbortController(), on = {signal: life.signal};
  const el = (tag, attrs = {}, ...kids) => {
    const x = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k.startsWith("on")) x.addEventListener(k.slice(2), v, on);
      else if (k === "html") x.innerHTML = v;
      else if (v != null && v !== false) x.setAttribute(k, v === true ? "" : v);
    }
    x.append(...kids.flat().filter(k => k != null && k !== "" && k !== false));
    return x;
  };
  const canvas = el("canvas", {class: "gm-canvas", "aria-label": "GAP 图谱：双指缩放，点节点看详情"});
  const title = el("div", {class: "gm-title"});
  // 日历按钮：点一下打开日历；按住上下拨，一天一天换（见下面「快速锁定」）
  const calBtn = el("button", {type: "button", class: "gm-icon gm-cal-btn", "aria-label": "日历：点开选一天，或上下拨动换日期", html: ICONS.cal});
  const modeBtn = el("button", {type: "button", class: "gm-icon gm-mode", onclick: () => setMode(mode === "graph" ? "saturn" : "graph")});
  const leftBtn = el("button", {type: "button", class: "gm-icon gm-left", onclick: () => mode === "graph" ? (panel.hidden ? openPanel() : closePanel()) : toggleText()});
  // 左上角是菜单（☰，和别的页面一样）；图谱设置 / 小眼睛放到右上，日历和切换按钮中间
  const menuBtn = options.menu && el("button", {type: "button", class: "gm-icon gm-menu-btn", "aria-label": "菜单", html: ICONS.menu, onclick: () => options.menu()});
  const top = el("div", {class: "gm-top"}, el("div", {class: "gm-icons gm-icons-left"}, ...(menuBtn ? [menuBtn] : [])), title, el("div", {class: "gm-icons"}, calBtn, leftBtn, modeBtn));
  const legend = el("div", {class: "gm-legend"});
  const info = el("div", {class: "gm-info", hidden: true});
  const infoTitle = el("strong"), infoSub = el("small"), infoBtn = el("button", {type: "button"});
  info.append(el("div", {}, infoTitle, infoSub), infoBtn);
  const cal = el("div", {class: "gm-cal", role: "dialog", "aria-label": "日历", hidden: true});
  const panel = el("div", {class: "gm-panel", hidden: true});
  panel.addEventListener("scroll", () => panel.classList.toggle("scrolled", panel.scrollTop > 2), {passive: true});
  const chip = el("button", {type: "button", class: "gm-chip", hidden: true});
  root.replaceChildren(canvas, top, legend, info, cal, panel, chip);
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
  const gapNodes = nodes.filter(n => n.kind === "gap");
  const dayCount = new Map();
  for (const n of gapNodes) if (n.day) dayCount.set(n.day, (dayCount.get(n.day) || 0) + 1);
  const days = [...dayCount.keys()].sort();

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
    const seedSet = until ? visibleIds(nodes, {full: settings.full, cards: settings.cards}) : visible;
    sim.setSeeds(seedPositions(nodes, seedSet), visible, id => byId.get(id)?.parent);
    if (first) { sim.place(); sim.alpha = .25; } else sim.reheat(.5);
    wake();
  }
  applyForces();

  // ---------- 视图、主题、颜色 ----------
  let W = 0, H = 0, dpr = 1, touched = false, canvasLive = true;
  const view = {x: 0, y: 0, k: .3};
  let anim = null, fling = null;
  let theme = {}, shades = new Map();
  let mode = "graph", textOff = false;
  try { mode = localStorage.getItem(MODE_KEY) === "saturn" ? "saturn" : "graph"; } catch {}
  function readTheme() {
    const css = getComputedStyle(root);
    const bg = css.getPropertyValue("--iris-bg").trim() || "#0e0c12";
    const [r, g, b] = rgb(bg), light = (r * .299 + g * .587 + b * .114) > 150;
    theme = {bg, fg: css.getPropertyValue("--iris-fg").trim() || "#eee", muted: css.getPropertyValue("--iris-muted").trim() || "#999",
      err: css.getPropertyValue("--iris-c2").trim() || "#ff6b5a", light, colors: PALETTE[light ? "light" : "dark"]};
    shades = new Map();
    buildLegend();
    wake();
  }
  const baseColor = cat => { const i = CATS.indexOf(cat); return i < 0 ? theme.muted : theme.colors[i]; };
  // 同一类按层级分深浅：大类最饱和，越往下的骨架越淡，卡片最亮
  function colorOf(n) {
    const key = n.category + "|" + n.kind + "|" + (n.kind === "branch" ? Math.min(n.depth, 3) : 0);
    let c = shades.get(key);
    if (!c) {
      const base = baseColor(n.category), bg = theme.bg;
      const t = n.kind === "category" ? 0 : n.kind === "branch" ? (n.depth <= 2 ? .28 : .42) : n.kind === "leaf" ? .52 : 0;
      c = n.kind === "gap" ? (theme.light ? mix(base, "#000000", .06) : mix(base, "#ffffff", .22)) : mix(base, bg, t);
      shades.set(key, c);
    }
    return c;
  }
  function resize() {
    const r = root.getBoundingClientRect();
    if (!r.width || !r.height) return;
    dpr = Math.min(devicePixelRatio || 1, 2.5);
    const changed = r.width !== W || r.height !== H;
    W = r.width; H = r.height;
    canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
    canvas.style.width = W + "px"; canvas.style.height = H + "px";
    if (changed && !touched) fitTo(selected ? focus : lit, false);
    wake();
  }
  const insets = () => {
    const css = getComputedStyle(root);
    const sat = parseFloat(css.getPropertyValue("--sat")) || 0, sab = parseFloat(css.getPropertyValue("--sab")) || 0;
    // 底部被什么挡着：日历 > 信息条 > 图例
    return {top: sat + 64, bottom: sab + (!cal.hidden ? cal.offsetHeight + 28 : info.hidden ? 70 : 120)};
  };
  const toScreen = (x, y) => [x * view.k + view.x, y * view.k + view.y];
  const toWorld = (sx, sy) => [(sx - view.x) / view.k, (sy - view.y) / view.k];
  function radiusPx(n) {
    const base = n.kind === "branch" && n.depth > 2 ? BASE.branch * .82 : BASE[n.kind];
    let r = base * settings.nodeSize;
    if (n.kind === "gap") r *= 1 + .14 * Math.min(n.encounters || 1, 5) - (n.role === "side" ? .18 : 0);
    if (n.kind === "category") r *= 1 + Math.min(Math.sqrt(n.count) / 9, .8);
    const k = view.k, scale = k <= 1 ? k : Math.pow(k, .35);
    return Math.max(r * scale, MIN_PX[n.kind] * Math.sqrt(settings.nodeSize));
  }

  // ---------- 边界 ----------
  function contentBox() {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const s of S) {
      if (!s.on || s.kind === "root") continue;
      x0 = Math.min(x0, s.x); y0 = Math.min(y0, s.y); x1 = Math.max(x1, s.x); y1 = Math.max(y1, s.y);
    }
    return isFinite(x0) ? {x0, y0, x1, y1} : {x0: 0, y0: 0, x1: 0, y1: 0};
  }
  // 能放图的区域：左右留一点边，上面让开按钮，下面让开图例 / 信息条 / 日历
  function area() { const ins = insets(); return {x0: PAD, x1: W - PAD, y0: ins.top, y1: H - ins.bottom}; }
  function fitScale() {
    const b = contentBox(), a = area();
    return clamp(Math.min((a.x1 - a.x0) / Math.max(b.x1 - b.x0, 1), (a.y1 - a.y0) / Math.max(b.y1 - b.y0, 1)), .03, 6);
  }
  const kRange = () => { const f = fitScale(); return [f, f * 16]; };
  function limits(k = view.k) {
    const b = contentBox(), a = area();
    // 这个方向装得下：钉在正中；装不下：边缘不能离开屏幕边
    const axis = (c0, c1, s0, s1) => {
      if ((c1 - c0) * k <= s1 - s0) { const v = (s0 + s1) / 2 - (c0 + c1) / 2 * k; return [v, v]; }
      return [s1 - c1 * k, s0 - c0 * k];
    };
    const [xlo, xhi] = axis(b.x0, b.x1, a.x0, a.x1), [ylo, yhi] = axis(b.y0, b.y1, a.y0, a.y1);
    return {xlo, xhi, ylo, yhi};
  }
  const STRETCH = () => Math.min(W, H) * .1;
  // 松手、甩完、滚轮停下以后：越界的部分弹回来
  function settleBounds() {
    if (anim || pts.size) return;
    const [kmin, kmax] = kRange();
    const k = clamp(view.k, kmin, kmax);
    const cx = (W / 2 - view.x) / view.k, cy = (H / 2 - view.y) / view.k;
    let x = W / 2 - cx * k, y = H / 2 - cy * k;
    const L = limits(k);
    x = clamp(x, Math.min(L.xlo, L.xhi), Math.max(L.xlo, L.xhi));
    y = clamp(y, Math.min(L.ylo, L.yhi), Math.max(L.ylo, L.yhi));
    if (Math.abs(x - view.x) + Math.abs(y - view.y) + Math.abs(k - view.k) * 100 > .8)
      animateTo((W / 2 - x) / k, (H / 2 - y) / k, k, 380);
  }

  // ---------- 聚焦与筛选 ----------
  let selected = null, focus = null, lit = null;
  const filter = {category: "", day: ""};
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
  const matches = n => (!filter.category || n.category === filter.category) && (!filter.day || n.day === filter.day);
  // live：正在拨日期 / 滑图例，只换高亮，不飞镜头、不通知土星（松手再做）
  function applyFilter(fly = true, live = false) {
    if (!filter.category && !filter.day) lit = null;
    else {
      lit = new Set();
      for (const n of gapNodes) if (matches(n)) for (let p = n; p; p = byId.get(p.parent)) lit.add(p.id);
      if (filter.category) lit.add(filter.category);
    }
    const count = gapNodes.filter(matches).length;
    title.textContent = [filter.category, filter.day && dayText(filter.day), (filter.category || filter.day) ? count + " 张" : ""].filter(Boolean).join(" · ");
    for (const b of legend.children) b.classList.toggle("on", b.dataset.cat === filter.category);
    legend.classList.toggle("picking", !!filter.category);
    if (!cal.hidden) renderCal();
    // 土星近景里拨日期 / 滑类别：每一格都马上告诉土星，跟图谱一样滑到哪亮到哪
    if (!live || mode === "saturn") options.saturn?.filter({...filter});
    clearSelection();
    if (fly && mode === "graph") fitTo(lit && lit.size > 1 ? lit : null);
  }
  const isLit = id => focus ? focus.has(id) : !lit || lit.has(id);

  // ---------- 画 ----------
  const labelCache = new Map();
  const measure = document.createElement("canvas").getContext("2d");
  function wrap(text, font, max, lines = 2) {
    const key = font + "|" + max + "|" + lines + "|" + text;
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
    if (n.kind === "root" || n.kind === "category") return null;  // 大类看底部图例
    const f = settings.textFade;
    const at = n.kind === "branch" ? (n.depth === 2 ? SHOW_AT.branch2 : SHOW_AT.branch) : SHOW_AT[n.kind];
    const forced = focus && focus.has(n.id) && (n.kind !== "gap" || focus.size < 40);
    let fade = clamp((k - at * f) / (at * f * .35), 0, 1);
    if (forced) fade = 1;
    if (!fade) return null;
    if (n.kind === "gap") {
      const long = forced && n.id === selected?.id || k >= SHOW_AT.gapLong * f;
      return {text: long ? n.label : n.short || n.label, size: 11.5, weight: 400, fade, long};
    }
    return {text: n.label, size: n.kind === "leaf" ? 11.5 : 12, weight: n.kind === "leaf" ? 400 : 560, fade};
  }
  const PRIORITY = {branch: 2, leaf: 4, gap: 5};

  function draw() {
    const k = view.k, lw = settings.linkWidth, rel = k / fitScale();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.setTransform(dpr * k, 0, 0, dpr * k, dpr * view.x, dpr * view.y);
    const dimAlpha = theme.light ? .1 : .08;
    const showEpisodes = settings.episodes || selected?.kind === "gap";
    for (const pass of [false, true]) {
      for (const kind of ["tree", "attach", "same_episode"]) {
        if (kind === "same_episode" && !showEpisodes) continue;
        const base = kind === "tree" ? (theme.light ? .5 : .42) : kind === "attach" ? .42 : .55;
        ctx.lineWidth = (kind === "tree" ? 1 : .8) * lw / k;
        ctx.setLineDash(kind === "same_episode" ? [3 / k, 3 / k] : []);
        const groups = new Map();
        for (const e of sim.links) {
          if (e.kind !== kind) continue;
          const a = S[e.a], b = S[e.b];
          if (!a.on || !b.on || a.kind === "root" || (isLit(a.id) && isLit(b.id)) !== pass) continue;
          if (kind === "same_episode" && !settings.episodes && !pass) continue;
          // 连线用下游节点的颜色，跟着层级一起变深浅
          const c = colorOf(byId.get(b.id));
          if (!groups.has(c)) groups.set(c, []);
          groups.get(c).push(a, b);
        }
        ctx.globalAlpha = pass ? base : base * dimAlpha * 2;
        for (const [c, line] of groups) {
          ctx.strokeStyle = c; ctx.beginPath();
          for (let i = 0; i < line.length; i += 2) { ctx.moveTo(line[i].x, line[i].y); ctx.lineTo(line[i + 1].x, line[i + 1].y); }
          ctx.stroke();
        }
      }
    }
    ctx.setLineDash([]);
    const [wx0, wy0] = toWorld(-20, -20), [wx1, wy1] = toWorld(W + 20, H + 20);
    const memory = settings.color === "memory";
    for (const pass of [false, true]) {
      for (const s of S) {
        if (!s.on || s.kind === "root" || s.x < wx0 || s.x > wx1 || s.y < wy0 || s.y > wy1) continue;
        const n = byId.get(s.id), lt = isLit(s.id);
        if (lt !== pass) continue;
        const r = radiusPx(n) / k;
        let color = colorOf(n), alpha = lt ? 1 : dimAlpha * 2.2;
        if (n.kind === "gap" && memory) {
          const weak = n.lapses >= 2;
          const fresh = 1 - clamp((n.stability || 0) / 30, 0, 1);
          alpha *= weak ? 1 : .3 + .6 * fresh;
          if (weak && lt) { ctx.globalAlpha = .22; ctx.fillStyle = theme.err; ctx.beginPath(); ctx.arc(s.x, s.y, r * 2.6, 0, 7); ctx.fill(); }
          if (weak) color = theme.err;
        }
        ctx.globalAlpha = alpha;
        ctx.beginPath(); ctx.arc(s.x, s.y, r, 0, 7);
        if (n.kind === "leaf" && !n.count) {
          ctx.lineWidth = 1 / k; ctx.strokeStyle = color; ctx.globalAlpha = alpha * .7; ctx.stroke();
        } else { ctx.fillStyle = color; ctx.fill(); }
        if (n.id === selected?.id) { ctx.globalAlpha = 1; ctx.lineWidth = 2 / k; ctx.strokeStyle = theme.fg; ctx.beginPath(); ctx.arc(s.x, s.y, r + 3.5 / k, 0, 7); ctx.stroke(); }
      }
    }
    // 标签：屏幕坐标里画，按重要程度排队，挡住的跳过
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const cand = [];
    for (const s of S) {
      if (!s.on) continue;
      const n = byId.get(s.id);
      if (focus ? !focus.has(s.id) : lit && !lit.has(s.id)) continue;  // 变暗的节点不写字
      const [sx, sy] = toScreen(s.x, s.y);
      if (sx < -150 || sx > W + 150 || sy < -40 || sy > H + 40) continue;
      const lab = labelFor(n, rel);
      if (!lab) continue;
      let pri = PRIORITY[n.kind] + (n.kind === "branch" ? n.depth * .4 : 0) - (n.kind === "gap" ? Math.min(n.encounters || 1, 5) * .05 : 0);
      if (n.id === selected?.id) pri = -2; else if (focus?.has(n.id)) pri -= 1.5;
      if (!isLit(n.id)) pri += 3;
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
      const x = c.sx;
      let y = c.sy + c.r + 3;
      if (n.id === selected?.id && n.kind === "gap") y = c.sy - c.r - 5 - h;
      const box = [x - w.width / 2 - 2, y - 1, x + w.width / 2 + 2, y + h];
      if (hits(...box)) continue;
      placed.push(box); count++;
      ctx.font = font;
      ctx.globalAlpha = lab.fade * (isLit(n.id) ? 1 : .35);
      w.lines.forEach((line, i) => {
        const ly = y + i * (lab.size + 3);
        ctx.lineWidth = 3; ctx.strokeStyle = theme.bg; ctx.strokeText(line, x, ly);
        ctx.fillStyle = n.kind === "branch" ? (theme.light ? mix(baseColor(n.category), "#000000", .25) : mix(baseColor(n.category), "#ffffff", .45)) : theme.fg;
        ctx.fillText(line, x, ly);
      });
    }
    ctx.globalAlpha = 1;
  }

  // ---------- 循环 ----------
  let raf = 0, dirty = true, disposed = false;
  // 土星形态时图谱不画（看不见）；过渡动画期间还在画，切回来再接着画
  function wake() { dirty = true; if (!raf && !disposed && canvasLive) raf = requestAnimationFrame(frame); }
  function frame(t) {
    raf = 0;
    let busy = false;
    if (!sim.settled()) { sim.tick(); busy = true; }
    if (anim) {
      const p = clamp((t - anim.t0) / anim.ms, 0, 1), e = ease(p);
      view.k = anim.from.k * Math.pow(anim.to.k / anim.from.k, e);
      const cx = anim.from.cx + (anim.to.cx - anim.from.cx) * e, cy = anim.from.cy + (anim.to.cy - anim.from.cy) * e;
      view.x = W / 2 - cx * view.k; view.y = H / 2 - cy * view.k;
      if (p >= 1) { anim = null; settleBounds(); }  // 飞到的位置出界了（比如选中边上的卡）：贴回来
      busy = true;
    }
    if (fling) {
      const L = limits();
      view.x += fling.vx * 16; view.y += fling.vy * 16;
      fling.vx *= .92; fling.vy *= .92;
      // 甩到边界外：越出去减速越快，然后弹回
      if (view.x < L.xlo || view.x > L.xhi) fling.vx *= .55;
      if (view.y < L.ylo || view.y > L.yhi) fling.vy *= .55;
      if (Math.hypot(fling.vx, fling.vy) < .02) { fling = null; settleBounds(); }
      busy = true;
    }
    if (busy || dirty) { draw(); dirty = false; }
    if (busy) raf = requestAnimationFrame(frame);
  }
  function animateTo(cx, cy, k, ms = 520) {
    const from = {k: view.k, cx: (W / 2 - view.x) / view.k, cy: (H / 2 - view.y) / view.k};
    anim = {from, to: {k: clamp(k, .03, 8), cx, cy}, t0: performance.now(), ms};
    fling = null; wake();
  }
  function fitTo(ids, animate = true, maxK = fitScale() * 8) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const s of S) {
      if (!s.on || s.kind === "root" || ids && !ids.has(s.id)) continue;
      const x = s.ax || s.x, y = s.ay || s.y;
      x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
    }
    if (!isFinite(x0) || !W) return;
    const ins = insets(), padX = 30;
    const k = clamp(Math.min((W - padX * 2) / Math.max(x1 - x0, 1), (H - ins.top - ins.bottom) / Math.max(y1 - y0, 1)), .03, maxK);
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2 + (ins.bottom - ins.top) / 2 / k;
    if (animate) animateTo(cx, cy, k);
    else { view.k = k; view.x = W / 2 - cx * k; view.y = H / 2 - cy * k; wake(); }
  }

  // ---------- 信息条 ----------
  function showInfo(n) {
    if (n.kind === "gap") {
      infoTitle.textContent = n.label;
      infoSub.textContent = [n.day && dayText(n.day), n.direction, pathOf(byId.get(n.leaf)).join(" › ")].filter(Boolean).join("　");
      infoBtn.textContent = "打开卡片 ›";
    } else {
      infoTitle.textContent = pathOf(n).join(" › ") + " · " + n.count + " 张";
      infoSub.textContent = n.example || "";
      infoBtn.textContent = n.count ? "在列表中查看 ›" : "";
    }
    infoBtn.hidden = !infoBtn.textContent;
    info.hidden = false; legend.classList.add("away");
  }
  infoBtn.addEventListener("click", () => {
    if (!selected) return;
    if (selected.kind === "gap") { options.openCard(selected); return; }
    const ids = [];
    const walk = m => { if (m.kind === "gap") ids.push(m.gap_id); for (const c of children.get(m.id) || []) walk(c); };
    walk(selected);
    options.showList({...selected, id: pathOf(selected).join(" › ")}, ids);
  }, on);
  function select(n) {
    if (!n || n.kind === "root") { clearSelection(); return; }
    if (selected?.id === n.id && n.kind === "gap") { options.openCard(n); return; }
    closePanel(); closeCal();
    selected = n; focus = focusSet(n);
    showInfo(n);
    if (n.kind === "gap") {
      const s = P(n.id), k = Math.max(view.k, fitScale() * 6);
      animateTo(s.x, s.y + 40 / k, k, 420);
    } else fitTo(focus);
    wake();
  }
  function clearSelection() { selected = null; focus = null; info.hidden = true; legend.classList.toggle("away", !cal.hidden); wake(); }

  // ---------- 手势 ----------
  const pts = new Map();
  let gesture = null, lastTap = 0, wheelTimer = 0;
  function hitTest(sx, sy) {
    let best = null, bestD = Infinity;
    for (const pass of [true, false]) {
      for (const s of S) {
        if (!s.on || s.kind === "root") continue;
        if (pass && focus && !focus.has(s.id)) continue;
        const n = byId.get(s.id), [x, y] = toScreen(s.x, s.y), d = Math.hypot(x - sx, y - sy);
        const reach = pass ? Math.max(radiusPx(n) + 6, 14) : 12;
        if (d < reach && d - (n.kind === "gap" ? 2 : 0) < bestD) { best = n; bestD = d; }
      }
      if (best || !focus) break;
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
      gesture = {type: "one", x0: x, y0: y, t0: performance.now(), node: hitTest(x, y), moved: false, vx: 0, vy: 0,
        lx: x, ly: y, lt: performance.now(), vx0: view.x, vy0: view.y, L: limits()};
    } else if (pts.size === 2) {
      if (gesture?.dragging) release();
      const [a, b] = [...pts.values()];
      gesture = {type: "pinch", d0: Math.hypot(a.x - b.x, a.y - b.y), k0: view.k, w: toWorld((a.x + b.x) / 2, (a.y + b.y) / 2)};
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
      const [kmin, kmax] = kRange();
      // 缩放也有弹性：过了最小 / 最大还能再捏一点，松手弹回
      const raw = Math.log(g.k0 * Math.hypot(a.x - b.x, a.y - b.y) / Math.max(g.d0, 1));
      const k = Math.exp(soft(raw, Math.log(kmin), Math.log(kmax), .25));
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, L = limits(k);
      view.k = k;
      view.x = soft(mx - g.w[0] * k, L.xlo, L.xhi, STRETCH()); view.y = soft(my - g.w[1] * k, L.ylo, L.yhi, STRETCH());
      wake(); return;
    }
    if (g.type !== "one") return;
    if (!g.moved && Math.hypot(x - g.x0, y - g.y0) < 7) return;
    g.moved = true;
    const now = performance.now(), dt = Math.max(now - g.lt, 1);
    g.vx = (x - g.lx) / dt; g.vy = (y - g.ly) / dt; g.lx = x; g.ly = y; g.lt = now;
    if (g.node && g.node.kind !== "root") {
      const s = P(g.node.id), [wx, wy] = toWorld(x, y);
      s.fx = wx; s.fy = wy; g.dragging = true;
      sim.alphaTarget = .25; sim.reheat(.25); wake();
    } else {
      view.x = soft(g.vx0 + (x - g.x0), g.L.xlo, g.L.xhi, STRETCH());
      view.y = soft(g.vy0 + (y - g.y0), g.L.ylo, g.L.yhi, STRETCH());
      wake();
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
    if (g?.type === "pinch") { gesture = pts.size ? {type: "none"} : null; if (!pts.size) settleBounds(); return; }
    if (!g || g.type !== "one") { if (!pts.size) { gesture = null; settleBounds(); } return; }
    release();
    gesture = null;
    if (e.type === "pointercancel") { settleBounds(); return; }
    const [x, y] = local(e);
    if (!g.moved && performance.now() - g.t0 < 450) {
      if (g.node) select(g.node);
      else {
        const now = performance.now();
        if (now - lastTap < 320) { lastTap = 0; const [wx, wy] = toWorld(x, y); animateTo(wx, wy, Math.min(view.k * 2, kRange()[1]), 300); }
        else { lastTap = now; if (selected) clearSelection(); else closeCal(); }
      }
    } else if (!g.dragging && performance.now() - g.lt < 80 && Math.hypot(g.vx, g.vy) > .25) {
      fling = {vx: g.vx, vy: g.vy}; wake();
    } else settleBounds();
  }
  canvas.addEventListener("pointerup", up, on);
  canvas.addEventListener("pointercancel", up, on);
  canvas.addEventListener("wheel", e => {
    e.preventDefault(); touched = true; anim = null;
    const [x, y] = local(e), [kmin, kmax] = kRange();
    const k = clamp(view.k * Math.exp(-e.deltaY * (e.ctrlKey ? .01 : .0016)), kmin, kmax), f = k / view.k;
    view.x = x - (x - view.x) * f; view.y = y - (y - view.y) * f; view.k = k;
    wake(); clearTimeout(wheelTimer); wheelTimer = setTimeout(settleBounds, 160);
  }, {passive: false, signal: life.signal});

  // ---------- 图例：点一类只亮这一类，再点恢复 ----------
  function buildLegend() {
    const cats = CATS.filter(c => byId.has(c));
    const dot = c => mode === "saturn" ? SATURN_COLORS[CATS.indexOf(c)] : baseColor(c);
    if (legend.children.length === cats.length) {
      [...legend.children].forEach((b, i) => { b.querySelector("i").style.background = dot(cats[i]); });
      return;
    }
    legend.replaceChildren(...cats.map(c => el("button", {type: "button", "data-cat": c,
      onclick: () => { if (legendSlid) return; filter.category = filter.category === c ? "" : c; applyFilter(); }},
      el("i", {style: `background:${dot(c)}`}), c)));
    for (const b of legend.children) b.classList.toggle("on", b.dataset.cat === filter.category);
    legend.classList.toggle("picking", !!filter.category);
  }

  // ---------- 快速锁定 ----------
  // 日历按钮上上下拨：一格一天（往上越来越新，最上面是「全部日期」），按钮下面跟着显示拨到哪天；松手锁定。
  // 底部六类上左右滑：手指停在哪一类就是哪一类；松手锁定。点一下还是原来的「选中 / 取消」
  const scrubTip = el("div", {class: "gm-scrub", hidden: true, "aria-live": "polite"});
  root.append(scrubTip);
  const DAY_STEP = 22;
  let calScrub = null, legScrub = null, legendSlid = false;
  const dayLine = d => d ? `${dayText(d)} · ${gapNodes.filter(n => n.day === d && (!filter.category || n.category === filter.category)).length} 张` : "全部日期";
  function showTip(seq, at) {
    const r = calBtn.getBoundingClientRect(), box = root.getBoundingClientRect();
    scrubTip.style.left = (r.left + r.width / 2 - box.left) + "px";
    scrubTip.style.top = (r.bottom - box.top + 6) + "px";
    // 像一个小滚轮：上一天淡、当前亮、下一天淡
    scrubTip.replaceChildren(...[-1, 0, 1].map(o => {
      const i = at + o;
      return el("span", {class: o ? "dim" : "on"}, i >= 0 && i < seq.length ? dayLine(seq[i]) : "");
    }));
    scrubTip.hidden = false;
  }
  calBtn.addEventListener("pointerdown", e => {
    if (!e.isPrimary) return;
    calBtn.setPointerCapture(e.pointerId);
    const seq = [...days, ""];
    const at = filter.day && seq.includes(filter.day) ? seq.indexOf(filter.day) : seq.length - 1;
    calScrub = {y0: e.clientY, seq, at0: at, at, moved: false};
  }, on);
  calBtn.addEventListener("pointermove", e => {
    const s = calScrub;
    if (!s) return;
    const dy = e.clientY - s.y0;
    if (!s.moved && Math.abs(dy) < 8) return;
    if (!s.moved) { s.moved = true; closeCal(); closePanel(); clearSelection(); calBtn.classList.add("on"); }
    const at = clamp(s.at0 - Math.round(dy / DAY_STEP), 0, s.seq.length - 1);
    if (at !== s.at) { s.at = at; filter.day = s.seq[at]; applyFilter(false, true); options.haptic?.(); }
    showTip(s.seq, s.at);
  }, on);
  const calEnd = e => {
    const s = calScrub;
    calScrub = null;
    if (!s) return;
    if (!s.moved) { if (e.type === "pointerup") cal.hidden ? openCal() : closeCal(); return; }
    calBtn.classList.remove("on");
    setTimeout(() => { if (!calScrub) scrubTip.hidden = true; }, 700);  // 松手后日期多停一会儿再收
    applyFilter(true);
  };
  calBtn.addEventListener("pointerup", calEnd, on);
  calBtn.addEventListener("pointercancel", calEnd, on);
  calBtn.addEventListener("click", e => e.preventDefault(), on);

  legend.addEventListener("pointerdown", e => { if (e.isPrimary) legScrub = {x0: e.clientX, id: e.pointerId, moved: false}; }, on);
  legend.addEventListener("pointermove", e => {
    const s = legScrub;
    if (!s || e.pointerId !== s.id) return;
    if (!s.moved && Math.abs(e.clientX - s.x0) < 8) return;
    if (!s.moved) { s.moved = true; legend.setPointerCapture(e.pointerId); clearSelection(); closeCal(); }
    const buttons = [...legend.children];
    let hit = null, best = Infinity;
    for (const b of buttons) {
      const q = b.getBoundingClientRect(), d = Math.abs(e.clientX - (q.left + q.width / 2));
      if (d < best) { best = d; hit = b; }
    }
    if (hit && hit.dataset.cat !== filter.category) { filter.category = hit.dataset.cat; applyFilter(false, true); options.haptic?.(); }
  }, on);
  const legEnd = () => {
    const s = legScrub;
    legScrub = null;
    if (!s?.moved) return;
    legendSlid = true; setTimeout(() => { legendSlid = false; }, 80);  // 吞掉松手时那一下 click
    applyFilter(true);
  };
  legend.addEventListener("pointerup", legEnd, on);
  legend.addEventListener("pointercancel", legEnd, on);

  // ---------- 日历：和土星一样从底部升起，点一天只亮那天的卡 ----------
  let month = days.length ? days[days.length - 1].slice(0, 7) : new Date().toISOString().slice(0, 7);
  function renderCal() {
    const [y, m] = month.split("-").map(Number);
    const first = new Date(y, m - 1, 1).getDay(), total = new Date(y, m, 0).getDate();
    const now = new Date(Date.now() - 4 * 3600e3);
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const grid = el("div", {class: "gm-cal-grid"}, ...[..."日一二三四五六"].map(w => el("span", {class: "w"}, w)));
    for (let i = 0; i < first; i++) grid.append(el("span"));
    for (let d = 1; d <= total; d++) {
      const key = `${month}-${String(d).padStart(2, "0")}`, n = dayCount.get(key) || 0;
      grid.append(el("button", {type: "button", disabled: !n,
        class: [n && "has", key === filter.day && "on", key === today && "today"].filter(Boolean).join(" "),
        onclick: () => { filter.day = filter.day === key ? "" : key; applyFilter(); }}, String(d), el("i", {class: "dot"})));
    }
    const prev = days.some(d => d < month + "-01"), next = days.some(d => d > month + "-31");
    const step = dir => { const t = new Date(y, m - 1 + dir, 1); month = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}`; renderCal(); };
    const n = filter.day ? gapNodes.filter(matches).length : 0;
    cal.replaceChildren(
      el("div", {class: "gm-cal-top"},
        el("button", {type: "button", class: "gm-cal-nav", "aria-label": "上个月", disabled: !prev, onclick: () => step(-1)}, "‹"),
        el("span", {class: "gm-cal-title"}, `${y} 年 ${m} 月`),
        el("button", {type: "button", class: "gm-cal-nav", "aria-label": "下个月", disabled: !next, onclick: () => step(1)}, "›"),
        el("button", {type: "button", class: "gm-x", "aria-label": "收起日历", onclick: closeCal}, "×")),
      grid,
      el("div", {class: "gm-cal-day"}, filter.day
        ? [el("span", {}, el("b", {}, dayText(filter.day)), `${n} 张${filter.category ? "（" + filter.category + "）" : ""}`),
           el("button", {type: "button", onclick: () => { filter.day = ""; applyFilter(); }}, "看全部日期")]
        : [el("span", {}, "有点的日子整理过 GAP，点一天只看那天的卡")]));
  }
  function openCal() { closePanel(); clearSelection(); renderCal(); cal.hidden = false; legend.classList.add("away"); calBtn.classList.add("on"); }
  function closeCal() {
    if (cal.hidden) return false;
    cal.hidden = true; calBtn.classList.remove("on"); legend.classList.toggle("away", !info.hidden);
    if (lit && !selected) fitTo(lit.size > 1 ? lit : null);  // 日历收起，高亮的卡重新摆到屏幕中间
    return true;
  }

  // ---------- 两种形态：图谱 / 土星近景 ----------
  // 切换是一次「穿越」：去土星时图谱缩小淡出（退到远处），土星从稍大处收拢淡入（迎面而来）；回图谱反过来。
  // 图例的色点、左右两个按钮的图标同时渐变
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const EASE = "cubic-bezier(.22,.8,.24,1)", MS = 560;
  function setMode(next, first = false) {
    if (next === mode && !first) return;
    mode = next;
    try { localStorage.setItem(MODE_KEY, mode); } catch {}
    closePanel(); clearSelection(); stop();
    root.dataset.mode = mode;
    const swapIcons = () => {
      modeBtn.innerHTML = mode === "graph" ? ICONS.saturn : ICONS.graph;
      modeBtn.setAttribute("aria-label", mode === "graph" ? "切到土星近景" : "切到图谱");
      leftBtn.innerHTML = mode === "graph" ? ICONS.tune : ICONS.eye;
      leftBtn.setAttribute("aria-label", mode === "graph" ? "图谱设置" : textOff ? "显示文字" : "隐藏文字");
    };
    if (mode === "graph") { textOff = false; root.classList.remove("text-off"); leftBtn.classList.remove("on"); }
    buildLegend();
    const host = options.saturn?.host;
    for (const a of [...canvas.getAnimations(), ...(host?.getAnimations() || [])]) a.cancel();
    if (mode === "saturn") { options.saturn?.show(); options.saturn?.filter({...filter}); }
    else { canvas.style.visibility = ""; canvasLive = true; resize(); wake(); }
    if (first || reduce || !host) {
      swapIcons();
      if (mode === "saturn") { canvas.style.visibility = "hidden"; canvasLive = false; } else options.saturn?.hide();
      options.onMode?.(mode);
      return;
    }
    for (const b of [leftBtn, modeBtn]) b.animate([{opacity: 1, transform: "none"}, {opacity: 0, transform: "scale(.6) rotate(-30deg)"}],
      {duration: 160, easing: "ease-in"}).finished.then(() => {
        swapIcons();
        b.animate([{opacity: 0, transform: "scale(.6) rotate(30deg)"}, {opacity: 1, transform: "none"}], {duration: 220, easing: EASE});
      }, () => swapIcons());
    const far = [{opacity: 1, transform: "none"}, {opacity: 0, transform: "scale(.82)"}];
    const near = [{opacity: 0, transform: "scale(1.1)"}, {opacity: 1, transform: "none"}];
    const back = [{opacity: 1, transform: "none"}, {opacity: 0, transform: "scale(1.1)"}];
    const rise = [{opacity: 0, transform: "scale(.82)"}, {opacity: 1, transform: "none"}];
    if (mode === "saturn") {
      host.animate(near, {duration: MS, easing: EASE});
      canvas.animate(far, {duration: MS * .8, easing: EASE, fill: "forwards"}).finished.then(() => {
        if (mode !== "saturn") return;
        canvas.style.visibility = "hidden"; canvasLive = false;
        for (const a of canvas.getAnimations()) a.cancel();
      }, () => {});
    } else {
      canvas.animate(rise, {duration: MS, easing: EASE});
      host.animate(back, {duration: MS * .8, easing: EASE, fill: "forwards"}).finished.then(() => {
        if (mode !== "graph") return;
        options.saturn?.hide();
        for (const a of host.getAnimations()) a.cancel();
      }, () => {});
    }
    options.onMode?.(mode);
  }
  // 小眼睛：藏起标题、日历、图例，只看土星
  function toggleText() {
    textOff = !textOff;
    root.classList.toggle("text-off", textOff);
    leftBtn.classList.toggle("on", textOff);
    leftBtn.setAttribute("aria-label", textOff ? "显示文字" : "隐藏文字");
    if (textOff) closeCal();
  }

  // ---------- 设置面板 ----------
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
    for (const [v, label] of [["category", "按大类"], ["memory", "按记忆"]])
      seg.append(el("button", {type: "button", "aria-pressed": String(settings.color === v), onclick: () => set("color", v)}, label));
    shown.append(el("div", {class: "gm-row"}, el("span", {}, "着色", el("small", {}, "按记忆：常忘的红亮，记牢的变淡")), seg));
    rows.push(shown);
    for (const [name, list] of Object.entries(sliders)) {
      const sec = el("section", {}, el("h4", {}, name));
      for (const [key, label, min, max, lo, hi] of list) {
        const input = el("input", {type: "range", min, max, step: .05, oninput: e => set(key, +e.target.value, false), onchange: () => saveSettings(settings)});
        input.value = settings[key];
        sec.append(el("label", {class: "gm-slider"}, el("span", {}, label, lo ? el("small", {}, lo + " — " + hi) : ""), input));
      }
      rows.push(sec);
    }
    rows.push(el("footer", {},
      el("button", {type: "button", class: "gm-play", disabled: days.length < 2, onclick: () => { closePanel(); play(); }}, "▶ 生长回放"),
      el("button", {type: "button", onclick: () => {
        settings = {...DEFAULTS}; saveSettings(settings); applyForces(); relayout(); buildPanel(); fitTo(null); }}, "恢复默认")));
    panel.replaceChildren(...rows);
  }
  function set(key, value, save = true) {
    settings[key] = value;
    if (save) saveSettings(settings);
    if (key === "full" || key === "cards") { clearSelection(); relayout(); setTimeout(() => fitTo(lit), 60); }
    else if (key in FORCES) { applyForces(); sim.reheat(.45); }
    if (key === "color") buildPanel();
    labelCache.clear(); wake();
  }
  function openPanel() { closeCal(); buildPanel(); panel.hidden = false; leftBtn.classList.add("on"); }
  function closePanel() { if (panel.hidden) return false; panel.hidden = true; leftBtn.classList.remove("on"); return true; }

  // ---------- 生长回放 ----------
  let playing = 0;
  function play() {
    if (playing || days.length < 2) return;
    clearSelection(); closeCal();
    let i = 0;
    until = days[0]; relayout(); fitTo(null);
    const step = () => {
      const day = days[i], n = gapNodes.filter(x => x.day <= day).length;
      chip.textContent = `${dayText(day)} · ${n} 张　■`;
      until = day; relayout();
      i++;
      playing = setTimeout(i < days.length ? step : stop, i < days.length ? clamp(9000 / days.length, 260, 700) : 1400);
    };
    chip.hidden = false; step();
  }
  function stop() { clearTimeout(playing); playing = 0; chip.hidden = true; if (until) { until = null; relayout(); } }
  chip.addEventListener("click", stop, on);

  // ---------- 生命周期 ----------
  const ro = new ResizeObserver(resize); ro.observe(root);
  const mo = new MutationObserver(readTheme); mo.observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  matchMedia("(prefers-color-scheme: light)").addEventListener("change", readTheme, on);
  readTheme();
  relayout(true);
  setMode(mode, true);
  resize();
  applyFilter(false);
  requestAnimationFrame(() => options.loaded?.());

  return {
    // 返回键：先收起最上面那层（菜单、日历、设置、回放、选中），都没有就返回 false
    back() { return closePanel() || closeCal() || (playing ? (stop(), true) : false) || (selected ? (clearSelection(), true) : false)
      || (textOff ? (toggleText(), true) : false); },
    get mode() { return mode; },
    screenOf(id) { const s = P(id); return s?.on ? toScreen(s.x, s.y) : null; },  // 界面检查脚本用
    destroy() {
      disposed = true; stop(); cancelAnimationFrame(raf); clearTimeout(wheelTimer); life.abort(); ro.disconnect(); mo.disconnect();
      root.replaceChildren();
    },
  };
}
