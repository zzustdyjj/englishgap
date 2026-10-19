// Saturn：GAP 库。环由你的 GAP 组成，一个 GAP 一块石头——颜色是类别，越亮记得越牢，今天到期的在发光。
// 底部图例点一类：这一类亮着，其他的隐下去。右上角进 GAP 列表、库状态。
// 在 App 里从首页左划进来（嵌在 iframe 里，背景透明，底下是 Iris 的雾）。
// 手指按在土星或环上：左右拖动转它，上下拖动换俯仰。按在旁边的星空里往右拖（或从屏幕左边那一条往右拖）：翻回 Iris，
// 交给父页面跟手。点石头看那条 GAP。
import * as THREE from "/static/vendor/three.module.min.js";

const $ = (s) => document.querySelector(s);
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const embedded = window.parent !== window;
// 状态栏、底部导航条的高度：一装好就从主页面拿（同源），别等第一次划进来才收到——那样标题会先贴着状态栏再跳下来
function syncInsets() {
  try {
    const cs = parent.getComputedStyle(parent.document.documentElement);
    for (const k of ["sat", "sab"]) {
      const v = cs.getPropertyValue(`--${k}`).trim();
      if (v) document.documentElement.style.setProperty(`--${k}`, v);
    }
  } catch {}
}
if (embedded) syncInsets();
const tell = (msg) => (embedded ? window.parent.postMessage(msg, location.origin) : null);
const CATEGORIES = [ // 环从内到外：每个类别一道环带
  ["单词", "#ffb27a"], ["表达", "#ff8a6a"], ["语法", "#ec6f93"], ["发音", "#c98bd8"], ["听力", "#8fb7e8"], ["语用", "#9fd3b8"],
];
const CAT_INDEX = Object.fromEntries(CATEGORIES.map(([c], i) => [c, i]));

// ---------- 场景 ----------
const canvas = $("#scene");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5)); // 手机上 1.5 倍已经很清楚，省一截 GPU
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(50, 1, 0.05, 500);
function resize() {
  renderer.setSize(innerWidth, innerHeight, false);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
}
addEventListener("resize", resize);
resize();

scene.add(new THREE.AmbientLight(0xffe8dc, 0.35));
const light = new THREE.DirectionalLight(0xffd9b8, 2.2); // 远处的太阳，从左上方照过来
light.position.set(-6, 3, 4);
scene.add(light);

function glowTexture(inner, outer) {
  const c = Object.assign(document.createElement("canvas"), { width: 256, height: 256 });
  const x = c.getContext("2d");
  const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
  g.addColorStop(0, inner); g.addColorStop(0.35, outer); g.addColorStop(1, "rgba(0,0,0,0)");
  x.fillStyle = g; x.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(c);
}

// 星云：几团大片模糊的雾，暖色和淡紫交织，慢慢漂移、呼吸
function cloudTexture(seed, rgb) {
  const c = Object.assign(document.createElement("canvas"), { width: 256, height: 256 });
  const x = c.getContext("2d");
  let r = seed;
  const rand = () => ((r = (r * 9301 + 49297) % 233280) / 233280);
  x.filter = "blur(18px)";
  for (let i = 0; i < 38; i++) { // 很多团软的光斑叠在一起，再整体模糊，就是一团星云
    const px = 128 + (rand() - 0.5) * 150, py = 128 + (rand() - 0.5) * 110, pr = 18 + rand() * 46;
    const g = x.createRadialGradient(px, py, 0, px, py, pr);
    g.addColorStop(0, `rgba(${rgb}, ${0.09 + rand() * 0.12})`);
    g.addColorStop(1, `rgba(${rgb}, 0)`);
    x.fillStyle = g;
    x.fillRect(0, 0, 256, 256);
  }
  return new THREE.CanvasTexture(c);
}
const nebulae = [];
[[1, "255, 150, 90", -40, 18, -70, 120], [2, "190, 110, 220", 50, -10, -80, 140], [3, "255, 110, 140", 10, 40, -95, 160],
  [4, "120, 150, 230", -60, -30, -60, 110]].slice(0, embedded ? 0 : 4).forEach(([seed, rgb, x, y, z, size]) => { // App 里底下已经有雾
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: cloudTexture(seed * 7 + 3, rgb), transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending, opacity: 0.8 }));
  sp.position.set(x, y, z);
  sp.scale.set(size, size * 0.7, 1);
  sp.userData = { base: sp.position.clone(), phase: seed * 1.7, rot: (seed % 2 ? 1 : -1) * 0.006 };
  scene.add(sp);
  nebulae.push(sp);
});

// 远处的星：很淡
{
  const n = 1400, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const v = new THREE.Vector3().randomDirection().multiplyScalar(120 + Math.random() * 80);
    pos.set([v.x, v.y, v.z], i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  scene.add(new THREE.Points(g, new THREE.PointsMaterial({ color: 0xf6e9e1, size: 0.35, sizeAttenuation: true, transparent: true, opacity: 0.55 })));
}

// ---------- 土星 ----------
function stripeTexture(colors) {
  const c = Object.assign(document.createElement("canvas"), { width: 64, height: 256 });
  const x = c.getContext("2d");
  let y = 0;
  while (y < 256) {
    const h = 8 + Math.random() * 22;
    x.fillStyle = colors[Math.floor(Math.random() * colors.length)];
    x.fillRect(0, y, 64, h);
    y += h;
  }
  x.filter = "blur(3px)"; // 条纹之间也是化开的
  x.drawImage(c, 0, 0);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
// 星球的边缘不是硬线：越靠近轮廓越透明，像隔着一层薄雾
function softEdge(mat, width = 0.5) {
  mat.transparent = true;
  mat.onBeforeCompile = (sh) => {
    sh.fragmentShader = sh.fragmentShader.replace("#include <dithering_fragment>", `#include <dithering_fragment>
      float facingSoft = abs(dot(normalize(normal), normalize(vViewPosition)));
      gl_FragColor.a *= smoothstep(0.0, ${width.toFixed(2)}, facingSoft);`);
  };
  return mat;
}
const planet = new THREE.Mesh(new THREE.SphereGeometry(0.62, 48, 48),
  softEdge(new THREE.MeshStandardMaterial({ map: stripeTexture(["#f2c99a", "#eab98a", "#f6d8b4", "#e2a77c"]), roughness: 0.9 })));
scene.add(planet);
const haze = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture("rgba(242, 201, 154, .35)", "rgba(242, 201, 154, .08)"),
  transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
haze.scale.set(2.1, 2.1, 1);
haze.renderOrder = -1; // 先画辉光，星球化开的边缘融进光里
scene.add(haze);

// ---------- 环：一个 GAP 一块石头 ----------
const ringGroup = new THREE.Group();
ringGroup.rotation.set(0.22, 0, -0.12);
scene.add(ringGroup);
let rocks = null, dust = null, rockData = [], signature = "";
const RING_IN = 0.8, BAND = 0.11, DUST = RING_IN + BAND * 6 + 0.08;

function buildRing(gaps) {
  if (rocks) { ringGroup.remove(rocks); rocks.geometry.dispose(); }
  const now = Date.now();
  rockData = gaps.map((g) => {
    const solved = g.status === "solved";
    const band = CAT_INDEX[g.category] ?? 1;
    const ang = Math.random() * Math.PI * 2;
    const rad = solved ? DUST + Math.random() * 0.18 : RING_IN + band * BAND + Math.random() * BAND * 0.9;
    const due = g.status === "active" && (!g.due_at || new Date(g.due_at).getTime() <= now);
    const seen = Math.min(6, g.encounters?.length || 1);
    const stab = g.stability ? Math.min(1, Math.log2(1 + g.stability) / 6) : 0.3;
    return { g, ang, rad, y: (Math.random() - 0.5) * 0.025, size: (solved ? 0.008 : 0.012) + seen * 0.003,
      spin: Math.random() * 2 - 1, due, solved, stab, color: solved ? "#8c8590" : CATEGORIES[band][1],
      cat: solved ? "已解决" : CATEGORIES[band][0], fade: 1 }; // fade：1 正常，选了别的类别时慢慢隐到很淡
  });
  const geo = new THREE.SphereGeometry(1, 16, 12); // 圆润的小球（之前的 20 面体看上去是六边形）
  const mat = new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.05 });
  rocks = new THREE.InstancedMesh(geo, mat, Math.max(1, rockData.length));
  rocks.count = rockData.length;
  const c = new THREE.Color();
  rockData.forEach((r, i) => rocks.setColorAt(i, rockColor(r, c)));
  ringGroup.add(rocks);
  if (!dust) { // 环上的细尘，让它远看也像一道环
    const n = 2600, pos = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const a = Math.random() * Math.PI * 2, r = RING_IN + Math.random() * BAND * 6;
      pos.set([Math.cos(a) * r, (Math.random() - 0.5) * 0.02, Math.sin(a) * r], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    dust = new THREE.Points(g, new THREE.PointsMaterial({ color: 0xf2d6bd, size: 0.008, transparent: true, opacity: 0.5 }));
    ringGroup.add(dust);
  }
}

// 记得越牢越亮；被图例“隐下去”时压到很暗（深色背景上就是半透明的感觉）
const tmpColor = new THREE.Color();
function rockColor(r, c = tmpColor) {
  return c.set(r.color).multiplyScalar((0.55 + 0.45 * r.stab) * (0.1 + 0.9 * r.fade));
}
let focusCat = null; // 图例选中的类别（null = 全部）
let focusConv = null; // 日历上选中的一天（那天的会话）：只亮那天记下的 GAP
const lit = (r) => (focusConv != null ? (r.g.encounters || []).some((e) => e.conversation_id === focusConv)
  : !focusCat || r.cat === focusCat);

const dummy = new THREE.Object3D();
function updateRocks(t, dt) {
  if (!rocks) return;
  const pulse = 0.5 + 0.5 * Math.sin(t * 2.4);
  let recolor = false;
  rockData.forEach((r, i) => {
    r.ang += dt * (0.03 / Math.sqrt(r.rad)); // 内圈转得快；整体很慢，显得稳
    const want = lit(r) ? 1 : 0;
    if (r.fade !== want) {
      r.fade = want > r.fade ? Math.min(1, r.fade + dt * 3) : Math.max(0, r.fade - dt * 3);
      rocks.setColorAt(i, rockColor(r));
      recolor = true;
    }
    dummy.position.set(Math.cos(r.ang) * r.rad, r.y, Math.sin(r.ang) * r.rad);
    dummy.rotation.set(t * r.spin * 0.5, t * r.spin * 0.35, 0);
    const lift = (focusCat || focusConv != null) && want ? 1.5 : 1; // 选中的这一类（这一天）稍微大一点
    const s = r.size * lift * (0.7 + 0.3 * r.fade) * (r.due && r.fade > 0.5 ? 1 + 0.3 * pulse : 1); // 今天到期的在一胀一缩地发光
    dummy.scale.setScalar(s);
    dummy.updateMatrix();
    rocks.setMatrixAt(i, dummy.matrix);
  });
  rocks.instanceMatrix.needsUpdate = true;
  if (recolor) rocks.instanceColor.needsUpdate = true;
  rocks.material.emissive = new THREE.Color(0xff9f6a).multiplyScalar(0.25 * pulse);
}

// ---------- 镜头：绕着土星，很慢地自己转；上下拖动换俯仰 ----------
// 角度分“目标值”和“当前值”：手指只改目标，当前值每帧平滑地追过去（滤掉抖动）
const view = { yaw: 0.4, yawT: 0.4, pitch: 0.62, pitchT: 0.62, velX: 0, velY: 0, dist: 0, lift: 0 };
const EDGE = () => innerWidth * 0.3; // 左边这三成：从这里往右拖总是回 Iris

// 土星和环此刻在屏幕上占的地方（环外沿投影成的一圈 + 星球的圆）：手指按在这里面是“抓住它转”
const ringOutline = [], tmpV = new THREE.Vector3();
function onSaturn(x, y) {
  const toScreen = (v) => { v.project(camera); return [(v.x + 1) / 2 * innerWidth, (1 - v.y) / 2 * innerHeight]; };
  ringOutline.length = 0;
  const r = DUST + 0.24;
  for (let i = 0; i < 32; i++) {
    const a = i / 32 * Math.PI * 2;
    ringOutline.push(toScreen(tmpV.set(Math.cos(a) * r, 0, Math.sin(a) * r).applyMatrix4(ringGroup.matrixWorld)));
  }
  let inside = false; // 射线法判断点在不在这一圈里
  for (let i = 0, j = ringOutline.length - 1; i < ringOutline.length; j = i++) {
    const [xi, yi] = ringOutline[i], [xj, yj] = ringOutline[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  if (inside) return true;
  const [cx, cy] = toScreen(tmpV.set(0, 0, 0)), [ex, ey] = toScreen(tmpV.copy(camera.up).multiplyScalar(0.62));
  return Math.hypot(x - cx, y - cy) < Math.hypot(ex - cx, ey - cy) + 24; // 环侧着看很扁时，星球本身也算
}
const baseDist = () => 4.6 + Math.max(0, innerHeight / innerWidth - 1) * 1.6; // 竖屏离远一点，整道环都在屏幕里
view.dist = baseDist() + 2.5; // 进来时从远处缓缓推近
function placeCamera() {
  camera.position.set(Math.sin(view.yaw) * Math.cos(view.pitch) * view.dist, Math.sin(view.pitch) * view.dist,
    Math.cos(view.yaw) * Math.cos(view.pitch) * view.dist);
  camera.lookAt(0, -0.05 - view.lift, 0); // 日历开着时土星抬到上半屏，不被面板挡住
}

// ---------- 文字 ----------
function applyUi(off) {
  document.body.classList.toggle("ui-off", off);
  $("#ui-toggle").setAttribute("aria-pressed", String(off));
  $("#ui-toggle").setAttribute("aria-label", off ? "显示文字" : "隐藏文字");
}
try { applyUi(localStorage.getItem("solarUiOff") === "1"); } catch {}
$("#ui-toggle").addEventListener("click", () => {
  const off = !document.body.classList.contains("ui-off");
  applyUi(off);
  try { localStorage.setItem("solarUiOff", off ? "1" : ""); } catch {}
});
$("#legend").innerHTML = [...CATEGORIES, ["已解决", "#8c8590"]]
  .map(([c, col]) => `<button type="button" data-cat="${c}" aria-pressed="false"><i style="background:${col}"></i>${c}</button>`).join("");
$("#legend").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-cat]");
  if (!b) return;
  focusCat = focusCat === b.dataset.cat ? null : b.dataset.cat; // 再点一下同一类：恢复全部
  tell({ type: "saturn:haptic", kind: "tick" });
  focusConv = null;
  $("#legend").classList.toggle("picking", !!focusCat);
  for (const x of $("#legend").querySelectorAll("button")) {
    x.classList.toggle("on", x.dataset.cat === focusCat);
    x.setAttribute("aria-pressed", String(x.dataset.cat === focusCat));
  }
});
// ---------- 日历：就在这一页里，从底部升起 ----------
const cal = { month: null, days: [], today: null, pick: null, poll: 0 };
const DAY_NAMES = ["一", "二", "三", "四", "五", "六", "日"];
function describeDay(d) {
  if (d.status === "running") return "正在整理…";
  if (d.status === "failed") return `整理失败${d.gaps ? ` · 已入库 ${d.gaps} 个 GAP` : ""}`;
  if (d.status === "pending") return `还有 ${d.pending} 条没整理${d.gaps ? ` · 已入库 ${d.gaps} 个 GAP` : ""}`;
  return d.gaps ? `记下 ${d.gaps} 个 GAP` : "这天没有新的 GAP";
}
async function loadCal(month = cal.month) {
  const r = await fetch(`/api/library/calendar${month ? `?month=${month}` : ""}`);
  if (!r.ok) return;
  Object.assign(cal, await r.json());
  renderCal();
}
function renderCal() {
  const [y, m] = cal.month.split("-").map(Number);
  $("#cal-title").textContent = `${y} · ${String(m).padStart(2, "0")}`;
  const byDay = new Map(cal.days.map((d) => [d.day, d]));
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7; // 周一开头
  let html = DAY_NAMES.map((w) => `<div class="w">${w}</div>`).join("") + "<div></div>".repeat(lead);
  for (let d = 1; d <= new Date(y, m, 0).getDate(); d++) {
    const key = `${cal.month}-${String(d).padStart(2, "0")}`, info = byDay.get(key);
    const cls = [info && "has", info?.status, key === cal.today && "today", cal.pick === key && "on"].filter(Boolean).join(" ");
    html += `<button type="button" data-day="${key}" class="${cls}"${info ? "" : " disabled"}><span>${d}</span><i class="dot"></i></button>`;
  }
  $("#cal-grid").innerHTML = html;
  renderDay();
}
function renderDay() {
  const d = cal.days.find((x) => x.day === cal.pick);
  if (!d) {
    $("#cal-day").innerHTML = `<span>点一天，环里只亮那天记下的 GAP</span>`;
    return;
  }
  const [, mm, dd] = d.day.split("-").map(Number);
  const retry = d.status === "pending" || d.status === "failed";
  $("#cal-day").innerHTML = `<span><b>${mm} 月 ${dd} 日</b>${esc(describeDay(d))}</span>`
    + (retry ? `<button type="button" id="cal-retry">${d.status === "failed" ? "重新整理" : "现在整理"}</button>` : "");
  $("#cal-retry")?.addEventListener("click", () => retryDay(d));
}
async function retryDay(d) {
  const r = await fetch(`/api/days/${d.day}/organize`, { method: "POST" });
  if (!r.ok) return;
  clearTimeout(cal.poll);
  const tick = async (n) => { // 整理要一会儿：每隔几秒看一眼，好了日历就变色
    await loadCal();
    load(); // 新记下的 GAP 也加进环里（有变化才重排）
    if (n > 0 && cal.days.some((x) => x.status === "running")) cal.poll = setTimeout(() => tick(n - 1), 5000);
  };
  tick(36);
}
$("#cal-grid").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-day]");
  if (!b || b.disabled) return;
  cal.pick = cal.pick === b.dataset.day ? null : b.dataset.day; // 再点一下同一天：取消
  tell({ type: "saturn:haptic", kind: "tick" });
  focusConv = cal.pick ? cal.days.find((x) => x.day === cal.pick)?.conversation_id ?? null : null;
  focusCat = null;
  $("#legend").classList.remove("picking");
  renderCal();
});
function shiftMonth(delta) {
  const [y, m] = cal.month.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  loadCal(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
}
$("#cal-prev").addEventListener("click", () => shiftMonth(-1));
$("#cal-next").addEventListener("click", () => shiftMonth(1));
function openCal() {
  closeCard();
  document.body.classList.add("cal-open");
  $("#cal").classList.add("open");
  $("#cal-btn").setAttribute("aria-expanded", "true");
  loadCal();
}
function closeCal() {
  if (!$("#cal").classList.contains("open")) return false;
  $("#cal").classList.remove("open");
  document.body.classList.remove("cal-open");
  $("#cal-btn").setAttribute("aria-expanded", "false");
  clearTimeout(cal.poll);
  cal.pick = null;
  focusConv = null; // 石头都亮回来
  return true;
}
$("#cal-btn").addEventListener("click", () => ($("#cal").classList.contains("open") ? closeCal() : openCal()));
$("#cal-close").addEventListener("click", closeCal);

// 退出中的可见按钮一被按下，就把土星的退场重新定向为进入。
document.addEventListener('pointerdown', e => {
  if (e.isPrimary && e.target.closest('button')) tell({ type:'saturn:interact' });
},true);
// ---------- 手势：抓住土星转；在星空里往右划回 Iris；点石头 ----------
const pointer = { down: false };
canvas.addEventListener("pointerdown", (e) => {
  canvas.setPointerCapture?.(e.pointerId);
  Object.assign(pointer, { down: true, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, st: performance.now(), moved: false,
    axis: null, t: performance.now(), onSaturn: onSaturn(e.clientX, e.clientY), ssx: e.screenX, ssy: e.screenY });
  view.velX = view.velY = 0;
});
canvas.addEventListener("pointermove", (e) => {
  if (!pointer.down) return;
  const tx = e.clientX - pointer.sx, ty = e.clientY - pointer.sy;
  if (!pointer.moved && Math.hypot(tx, ty) > 8) {
    pointer.moved = true;
    // 往右横拖，而且起手在星空里（或左边那一条）：翻回 Iris；按在土星或环上：拖着转它
    const sideways = tx > 0 && Math.abs(tx) > Math.abs(ty);
    pointer.axis = embedded && sideways && (pointer.sx < EDGE() || !pointer.onSaturn) ? "nav" : "rotate";
    if (pointer.axis === "nav") tell({ type: "saturn:drag-start", x: pointer.ssx, y: pointer.ssy });
  }
  if (pointer.axis === "nav") tell({ type: "saturn:drag", x: e.screenX, y: e.screenY }); // 屏幕坐标：这一层自己在跟着挪
  if (pointer.axis === "rotate") {
    const dx = e.clientX - pointer.x, dy = e.clientY - pointer.y, now = performance.now(), dtp = Math.max(8, now - pointer.t) / 1000;
    view.yawT -= dx * 0.006;
    view.pitchT = Math.min(1.3, Math.max(0.12, view.pitchT + dy * 0.004));
    view.velX = view.velX * 0.6 + (dx / dtp) * 0.4; // 记下手指的速度，松手后接着转一小段
    view.velY = view.velY * 0.6 + (dy / dtp) * 0.4;
    pointer.t = now;
  }
  pointer.x = e.clientX; pointer.y = e.clientY;
});
function endPointer(e, cancelled) {
  if (!pointer.down) return;
  pointer.down = false;
  const dx = e.clientX - pointer.sx, dy = e.clientY - pointer.sy;
  if (pointer.axis === "nav") return tell({ type: "saturn:drag-end", x: e.screenX });
  if (!embedded && (pointer.sx < EDGE() || !pointer.onSaturn) && dx > 60 && Math.abs(dx) > Math.abs(dy) * 1.4) return goHome();
  if (!pointer.moved && !cancelled) tap(e.clientX, e.clientY);
}
canvas.addEventListener("pointerup", (e) => endPointer(e, false));
canvas.addEventListener("pointercancel", (e) => endPointer(e, true));
addEventListener("keydown", (e) => {
  if (e.key === "Escape") return $("#card").classList.contains("open") ? closeCard() : goHome();
  if (e.key === "ArrowLeft") goHome();
});

function goHome() {
  closeCard();
  if (embedded) tell({ type: "saturn:close" });
  else location.href = "/";
}

function tap(x, y) {
  if (!rocks) return;
  // 石头很小：投影到屏幕上，点到 32px 以内最近的那块就算
  const m = new THREE.Matrix4(), v = new THREE.Vector3();
  let best = null, bestD = 32;
  for (let i = 0; i < rockData.length; i++) {
    if (rockData[i].fade < 0.5) continue;
    rocks.getMatrixAt(i, m);
    v.setFromMatrixPosition(m).applyMatrix4(rocks.matrixWorld).project(camera);
    if (v.z > 1) continue;
    const d = Math.hypot((v.x + 1) / 2 * innerWidth - x, (1 - v.y) / 2 * innerHeight - y);
    if (d < bestD) { bestD = d; best = i; }
  }
  if (best != null) { tell({ type: "saturn:interact" }); tell({ type: "saturn:haptic", kind: "tick" }); openGap(rockData[best]); }
  else if (!closeCal()) closeCard();
}

// ---------- 卡片 ----------
function closeCard() { $("#card").classList.remove("open"); }
$("#card .close").addEventListener("click", closeCard);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function openGap(r) {
  const g = r.g;
  const due = g.due_at ? new Date(g.due_at) : null;
  const days = due ? Math.round((due - Date.now()) / 86400000) : 0;
  const next = g.status === "solved" ? "已解决" : r.due ? "今天到期，可以复习了" : `${Math.max(1, days)} 天后复习`;
  $("#card-body").innerHTML = `<div class="tag">${esc(g.category)} · ${esc(g.label)}</div>
    <h2>${esc(g.unit.display)}${g.unit.sense ? `<span style="font-size:16px;font-style:normal">（${esc(g.unit.sense)}）</span>` : ""}</h2>
    <p>${esc(g.recall_question)}</p><p>${esc(g.answer)}</p>
    <div class="meta">${esc(next)} · 遇到 ${g.encounters?.length || 1} 次${g.stability ? ` · 记得住约 ${Math.max(1, Math.round(g.stability))} 天` : ""}</div>
    ${embedded ? `<button class="talk" type="button">和 Iris 聊这个</button>` : ""}`;
  $("#card-body .talk")?.addEventListener("click", () => { closeCard(); tell({ type: "saturn:discuss", gapId: g.id }); });
  $("#card").classList.add("open");
}

// ---------- 数据 ----------
async function load() {
  const r = await fetch("/api/gaps?status=");
  if (r.status === 401) { if (!embedded) location.href = "/login"; return; }
  const gaps = (await r.json()).filter((g) => !g.unit.ignored);
  const sig = gaps.map((g) => `${g.id}:${g.status}:${g.due_at}:${g.stability}`).join(",");
  if (sig !== signature) { buildRing(gaps); signature = sig; }
}

// ---------- 动画：只在看得见时渲染 ----------
let running = !embedded, last = performance.now(), loadTimer = 0;
function frame(now) {
  const t = now / 1000, dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const k = reduce ? 0.2 : 1;
  for (const n of nebulae) { // 星云很慢地漂移、呼吸
    const d = n.userData;
    n.position.set(d.base.x + Math.sin(t * 0.03 + d.phase) * 3, d.base.y + Math.cos(t * 0.025 + d.phase) * 2, d.base.z);
    n.material.rotation += d.rot * dt;
    n.material.opacity = 0.65 + 0.2 * Math.sin(t * 0.08 + d.phase);
  }
  planet.rotation.y += dt * 0.05 * k;
  updateRocks(t * k, dt * k);
  if (!pointer.down && (Math.abs(view.velX) > 1 || Math.abs(view.velY) > 1)) { // 松手后带一点惯性
    view.yawT -= view.velX * dt * 0.006;
    view.pitchT = Math.min(1.3, Math.max(0.12, view.pitchT + view.velY * dt * 0.004));
    const decay = Math.exp(-dt * 3.2);
    view.velX *= decay; view.velY *= decay;
  }
  const follow = 1 - Math.exp(-dt * (reduce ? 20 : 3.5)); // 平滑滤波：越小越稳越慢
  view.pitch += (view.pitchT - view.pitch) * follow;
  view.yaw += (view.yawT - view.yaw) * follow;
  view.dist += (baseDist() - view.dist) * (1 - Math.exp(-dt * 1.4));
  view.lift += ((document.body.classList.contains("cal-open") ? 1.15 : 0) - view.lift) * (1 - Math.exp(-dt * 4));
  if (!pointer.down) view.yawT += dt * 0.025 * k; // 没人碰时，镜头自己很慢地绕着转
  placeCamera();
  renderer.render(scene, camera);
  if (running) requestAnimationFrame(frame);
}
function start() {
  if (running) return;
  running = true;
  last = performance.now();
  requestAnimationFrame(frame);
}

// App 里：父页面告诉我什么时候露出来、什么时候藏起来，以及状态栏的高度
addEventListener("message", (e) => {
  if (e.origin !== location.origin || !e.data) return;
  if (e.data.type === "saturn:show") {
    for (const k of ["sat", "sab"]) if (e.data[k]) document.documentElement.style.setProperty(`--${k}`, e.data[k]);
    view.dist = baseDist() + 1.2; // 每次进来都从稍远处推近一点
    start();
    // 拉最新的 GAP 等滑进来以后再做：滑动途中解析数据、重建石头会顿一下
    clearTimeout(loadTimer);
    loadTimer = setTimeout(() => load().catch((err) => console.warn(err)), 450);
  } else if (e.data.type === "saturn:hide") {
    running = false;
    clearTimeout(loadTimer);
    closeCard();
    closeCal();
  } else if (e.data.type === "saturn:back") {
    if (closeCal()) return;
    if ($("#card").classList.contains("open")) return closeCard();
    goHome();
  }
});

if (!embedded) {
  load().catch((e) => console.warn(e));
  requestAnimationFrame(frame);
} else {
  placeCamera();
  renderer.render(scene, camera);
  tell({ type: "saturn:ready" });
  // 在后台先装好时就把石头排好，第一次划进来就是满的
  setTimeout(() => load().then(() => !running && renderer.render(scene, camera)).catch((err) => console.warn(err)), 800);
}
