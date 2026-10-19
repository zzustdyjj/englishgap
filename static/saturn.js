// Saturn：GAP 库。环由你的 GAP 组成，一个 GAP 一块石头——颜色是类别，越亮记得越牢，今天到期的在发光。
// 两种看法（右上角小眼睛里切换，镜头飞过去）：全景——整颗土星，石头绕着转；
// 近景——贴近星环，星球只露出一角，斜着的环横穿屏幕，环由一道道彩色光丝和细尘组成，GAP 是其中更亮的光点。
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
// 浅色主题时底下是浅色的雾：光丝、光点不能用“加亮”叠加（会被底色吃掉），改成正常叠加、颜色压深一点
function lightTheme() {
  try {
    const root = (embedded ? parent.document : document).documentElement;
    const t = root.dataset.theme;
    return t === "light" || (t === "system" && matchMedia("(prefers-color-scheme: light)").matches);
  } catch { return false; }
}
const CATEGORIES = [ // 环从内到外：每个类别一道环带。颜色取自土星壁纸的环：金 → 橙 → 玫红 → 紫 → 蓝 → 青
  ["单词", "#f6c77a"], ["表达", "#f0955a"], ["语法", "#e0607a"], ["发音", "#b65cc0"], ["听力", "#6f86e6"], ["语用", "#3fbfb2"],
];
const CAT_INDEX = Object.fromEntries(CATEGORIES.map(([c], i) => [c, i]));

// ---------- 场景 ----------
const canvas = $("#scene");
// 不开多重采样抗锯齿：光丝、光点本来就是柔的，看不出差别；开着的话手机没被触摸时（GPU 降频）只能画到 30 帧
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: true });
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
// 星球的纹理：壁纸里那种柔和的金色，横向的云带很淡、彼此化开（高一点的分辨率，近景里贴得很近也不糊）
function stripeTexture() {
  const c = Object.assign(document.createElement("canvas"), { width: 64, height: 1024 });
  const x = c.getContext("2d");
  const base = [[0, "#d8a560"], [0.2, "#e9be7e"], [0.42, "#f2cf93"], [0.5, "#e6b673"], [0.58, "#f0c98b"], [0.8, "#e2b06e"], [1, "#c99350"]];
  const g = x.createLinearGradient(0, 0, 0, 1024);
  for (const [o, col] of base) g.addColorStop(o, col);
  x.fillStyle = g;
  x.fillRect(0, 0, 64, 1024);
  for (let i = 0; i < 46; i++) { // 很淡的云带：深浅交替
    const y = Math.random() * 1024, h = 4 + Math.random() * 26;
    x.fillStyle = Math.random() < 0.5 ? `rgba(150, 95, 40, ${0.05 + Math.random() * 0.1})` : `rgba(255, 236, 200, ${0.05 + Math.random() * 0.12})`;
    x.fillRect(0, y, 64, h);
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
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
const planet = new THREE.Mesh(new THREE.SphereGeometry(0.62, 96, 96),
  softEdge(new THREE.MeshStandardMaterial({ map: stripeTexture(), roughness: 0.85 }), 0.16)); // 边缘只化开一点：近景里轮廓是清楚的
scene.add(planet);
const haze = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture("rgba(242, 201, 154, .35)", "rgba(242, 201, 154, .08)"),
  transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
haze.scale.set(2.1, 2.1, 1);
haze.renderOrder = -1; // 先画辉光，星球化开的边缘融进光里
scene.add(haze);

// ---------- 环 ----------
// 两种看法用的是同一道环：每个类别一道环带（宽度按这一类有多少个 GAP），由很多细光丝、细尘和一层柔光组成；
// 每个 GAP 是一颗光点。全景里光点很小（GAP 越多越小），已解决的化进最外圈的尘埃；近景里光点大、带光晕，能点开。
// 星球和环都是半透明的，three.js 按“离镜头多远”排先后，而它们的中心是同一个点，顺序会随角度来回跳：
// 环先画的话，后画的星球会把整道环盖住（近处那段也像跑到了星球后面）。固定先画星球、再画环，
// 环自己和星球比深度：近的一侧挡在星球前面，远的一侧被星球挡住
const lerp = (a, b, t) => a + (b - a) * t;
const RING_ORDER = 1;
const ringGroup = new THREE.Group();
ringGroup.rotation.set(0.22, 0, -0.12);
scene.add(ringGroup);
const spinGroup = new THREE.Group(); // 环面里的转动：近景里手指拖着转的就是它（环面的角度不变）
ringGroup.add(spinGroup);
const RING_IN = 0.8, RING_W = 0.66, SOLVED_W = 0.2; // 类别环带从 0.8 排到 1.46，外面一圈是已解决
let RING_OUT = RING_IN + RING_W + 0.06 + SOLVED_W;
let rockData = [], signature = "", layoutKey = "", gapDots = null;
const near = { m: 0, target: 0, light: false, bands: null, spin: 0, spinT: 0, vel: 0, az: 0 };

// 环带的排布：每类至少一道细带（还没有的也留着位置），其余按数量分；已解决的在最外圈
function layoutBands(gaps) {
  const counts = CATEGORIES.map(([c]) => gaps.filter((g) => g.status !== "solved" && g.category === c).length);
  const total = counts.reduce((a, b) => a + b, 0);
  let r = RING_IN;
  const bands = CATEGORIES.map(([cat, col], i) => {
    const w = RING_W * (total ? 0.3 / 6 + 0.7 * counts[i] / total : 1 / 6);
    const b = { cat, col, r0: r, w, solved: false };
    r += w;
    return b;
  });
  bands.push({ cat: "已解决", col: "#b3a9b8", r0: r + 0.06, w: SOLVED_W, solved: true });
  RING_OUT = r + 0.06 + SOLVED_W;
  return bands;
}

function buildRing(gaps) {
  const bands = layoutBands(gaps);
  const now = Date.now();
  const byCat = Object.fromEntries(bands.map((b) => [b.cat, b]));
  rockData = gaps.map((g) => {
    const solved = g.status === "solved";
    const b = solved ? byCat["已解决"] : byCat[g.category] || bands[1];
    const due = g.status === "active" && (!g.due_at || new Date(g.due_at).getTime() <= now);
    const seen = Math.min(6, g.encounters?.length || 1);
    const stab = g.stability ? Math.min(1, Math.log2(1 + g.stability) / 6) : 0.3;
    return { g, ang: Math.random() * Math.PI * 2, rad: b.r0 + (0.1 + Math.random() * 0.8) * b.w, y: (Math.random() - 0.5) * 0.02,
      seen, due, solved, stab, color: solved ? "#a49aa8" : b.col, cat: solved ? "已解决" : g.category, fade: 1 };
  });
  // 光点：一个 GAP 一颗
  if (gapDots) { spinGroup.remove(gapDots); gapDots.geometry.dispose(); }
  gapDots = pointCloud(Math.max(1, rockData.length), !lightTheme(), true);
  gapDots.geometry.setDrawRange(0, rockData.length);
  gapDots.renderOrder = RING_ORDER + 1;
  spinGroup.add(gapDots);
  // 环带的宽度变了（某类多了不少）才重铺光丝和细尘
  const key = bands.map((b) => `${b.r0.toFixed(2)}:${b.w.toFixed(2)}`).join(",");
  if (key !== layoutKey) { layoutKey = key; buildBands(bands); }
}

// 圆点粒子：每个点自己的大小、颜色、透明度；中间实、边缘化开。twinkle：细尘里的亮点一闪一闪
function pointMaterial(additive, gap = false) {
  return new THREE.ShaderMaterial({
    uniforms: { scale: { value: innerHeight * 0.5 }, opacity: { value: 1 }, time: { value: 0 } },
    vertexShader: `attribute float psize; attribute vec3 pcolor; attribute float palpha; attribute float phase;
      varying vec3 vColor; varying float vAlpha; uniform float scale; uniform float time;
      void main() {
        vColor = pcolor;
        vAlpha = palpha * (phase > 0.0 ? 0.55 + 0.45 * sin(time * (0.8 + fract(phase * 7.3) * 2.2) + phase * 6.283) : 1.0);
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        gl_PointSize = max(1.0, psize * scale / -mv.z);
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: `uniform float opacity; varying vec3 vColor; varying float vAlpha;
      void main() {
        float d = length(gl_PointCoord - 0.5) * 2.0;
        if (d > 1.0) discard;
        float core = smoothstep(${gap ? "0.3" : "0.45"}, 0.0, d), halo = pow(1.0 - d, ${gap ? "2.0" : "3.0"}) * ${gap ? "0.6" : "0.35"};
        gl_FragColor = vec4(mix(vColor, vec3(1.0), core * ${gap ? "0.8" : "0.6"}), (core + halo) * vAlpha * opacity);
      }`,
    transparent: true, depthWrite: false, blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
  });
}
function pointCloud(n, additive, gap = false) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
  g.setAttribute("pcolor", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
  g.setAttribute("psize", new THREE.BufferAttribute(new Float32Array(n), 1));
  g.setAttribute("palpha", new THREE.BufferAttribute(new Float32Array(n), 1));
  g.setAttribute("phase", new THREE.BufferAttribute(new Float32Array(n), 1));
  const p = new THREE.Points(g, pointMaterial(additive, gap));
  p.frustumCulled = false;
  return p;
}
// 光丝：每个点沿着弧的切线方向，在屏幕上往两边各推开半个线宽；边缘透明度平滑地落到 0（着色器里抗锯齿，
// 不靠多重采样——那个太费 GPU，而 1 像素的硬线会有锯齿）。中线偏白，叠多了就是壁纸里那种发亮的光带
function ribbonMaterial(color, additive, hot) {
  return new THREE.ShaderMaterial({
    uniforms: { color: { value: color }, opacity: { value: 0 }, res: { value: new THREE.Vector2(1, 1) }, width: { value: 1.5 }, hot: { value: hot } },
    vertexShader: `attribute vec3 tangent3; attribute float side; attribute float salpha;
      uniform vec2 res; uniform float width; varying float vSide; varying float vAlpha;
      void main() {
        vec4 a = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        vec4 b = projectionMatrix * modelViewMatrix * vec4(position + tangent3 * 0.01, 1.0);
        vec2 sa = a.xy / a.w * res, sb = b.xy / b.w * res;
        vec2 dir = normalize(sb - sa + 1e-6);
        a.xy += vec2(-dir.y, dir.x) * side * width / res * a.w;
        gl_Position = a;
        vSide = side; vAlpha = salpha;
      }`,
    fragmentShader: `uniform vec3 color; uniform float opacity; uniform float hot; varying float vSide; varying float vAlpha;
      void main() {
        float edge = 1.0 - smoothstep(0.0, 1.0, abs(vSide));
        gl_FragColor = vec4(mix(color, vec3(1.0, 0.97, 0.9), hot * edge * edge), edge * vAlpha * opacity);
      }`,
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
    blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
  });
}
// 一层柔光：整道环带下面一层很淡的光雾，像照片里光带的泛光（真正的泛光后期在手机上太费）
function hazeMaterial(color, r0, r1) {
  return new THREE.ShaderMaterial({
    uniforms: { color: { value: color }, opacity: { value: 0 }, r0: { value: r0 }, r1: { value: r1 } },
    vertexShader: `varying float vR; void main() { vR = length(position.xy); gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `uniform vec3 color; uniform float opacity; uniform float r0; uniform float r1; varying float vR;
      void main() { float u = clamp((vR - r0) / (r1 - r0), 0.0, 1.0); gl_FragColor = vec4(color, pow(sin(u * 3.14159), 1.5) * opacity); }`,
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
  });
}

// 环带：光丝 + 细尘（含会闪的亮点）+ 柔光。数量按宽度分；光丝的亮度沿半径有起伏，看上去是一条条疏密不同的环
function buildBands(bands) {
  if (near.bands) for (const b of near.bands) for (const o of b.parts) { spinGroup.remove(o); o.geometry.dispose(); o.material.dispose(); }
  near.light = lightTheme();
  const additive = !near.light;
  const tint = (hex, k) => new THREE.Color(hex).multiplyScalar(k);
  const total = bands.reduce((n, b) => n + b.w, 0);
  near.bands = bands.map((b, bi) => {
    const share = b.w / total;
    // 沿半径的亮度起伏：几道亮、几道暗的缝
    const ripples = Array.from({ length: 5 }, () => [Math.random() * 6.28, 6 + Math.random() * 18]);
    const prof = (u) => 0.55 + 0.45 * ripples.reduce((s, [p, f]) => s + Math.sin(u * f + p), 0) / ripples.length * 1.6;
    const arcs = Math.round(9000 * share), seg = 18, c = tint(b.col, near.light ? 0.6 : 1);
    const pos = [], tan = [], side = [], alpha = [], index = [];
    for (let i = 0; i < arcs; i++) {
      // 每道带往两边各溢出三成、越往外越淡：相邻颜色交融，不是一条条分明的彩虹
      const u = -0.3 + Math.random() * 1.6, spill = u < 0 ? 1 + u / 0.3 : u > 1 ? 1 - (u - 1) / 0.3 : 1;
      const r = b.r0 + u * b.w, a0 = Math.random() * Math.PI * 2, len = 0.4 + Math.random() * 2.2;
      const bright = Math.max(0.05, prof(u)) * spill * (0.3 + Math.random() ** 2 * 0.7), y = (Math.random() - 0.5) * 0.01, base = pos.length / 3;
      for (let k = 0; k <= seg; k++) {
        const t = k / seg, ang = a0 + t * len, al = Math.sin(t * Math.PI) * bright * (near.light ? 0.7 : 0.75) * (b.solved ? 0.5 : 1);
        for (const sd of [-1, 1]) {
          pos.push(Math.cos(ang) * r, y, Math.sin(ang) * r);
          tan.push(-Math.sin(ang), 0, Math.cos(ang));
          side.push(sd);
          alpha.push(al);
        }
        if (k < seg) { const v = base + k * 2; index.push(v, v + 1, v + 2, v + 1, v + 3, v + 2); }
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("tangent3", new THREE.Float32BufferAttribute(tan, 3));
    g.setAttribute("side", new THREE.Float32BufferAttribute(side, 1));
    g.setAttribute("salpha", new THREE.Float32BufferAttribute(alpha, 1));
    g.setIndex(index);
    const streaks = new THREE.Mesh(g, ribbonMaterial(c, additive, bi === 0 ? 0.7 : bi === 1 ? 0.45 : 0.25)); // 内圈的金色最亮、偏白
    streaks.frustumCulled = false;
    // 细尘：大量小亮点，其中一成是会闪的大亮点
    const n = Math.round(36000 * share), sparks = pointCloud(n, additive), at = sparks.geometry.attributes;
    const sc = tint(b.col, near.light ? 0.65 : 1), white = new THREE.Color(1, 0.86, 0.55); // 壁纸里的闪点偏金
    for (let i = 0; i < n; i++) {
      const u = -0.15 + Math.random() * 1.3, r = b.r0 + u * b.w, ang = Math.random() * Math.PI * 2, big = Math.random() < (b.solved ? 0.06 : 0.16);
      at.position.setXYZ(i, Math.cos(ang) * r, (Math.random() - 0.5) * 0.016, Math.sin(ang) * r);
      const cc = big && !near.light ? sc.clone().lerp(white, 0.65) : sc;
      at.pcolor.setXYZ(i, cc.r, cc.g, cc.b);
      at.psize.setX(i, big ? 0.012 + Math.random() ** 2 * 0.035 : 0.003 + Math.random() ** 3 * 0.008);
      at.palpha.setX(i, (big ? 0.85 : 0.3 + Math.random() * 0.5) * Math.max(0.25, prof(Math.min(1, Math.max(0, u)))) * (b.solved ? 0.6 : 1));
      at.phase.setX(i, big || Math.random() < 0.3 ? 0.01 + Math.random() : 0);
    }
    const parts = [streaks, sparks];
    if (!near.light) { // 柔光（浅色主题底下是浅色的雾，加光雾只会发灰）
      const ring = new THREE.Mesh(new THREE.RingGeometry(b.r0 - 0.02, b.r0 + b.w + 0.02, 160, 1), hazeMaterial(tint(b.col, 0.5), b.r0 - 0.02, b.r0 + b.w + 0.02));
      ring.rotation.x = -Math.PI / 2;
      parts.unshift(ring);
    }
    if (b.solved && !near.light) { // 环外面也散着闪点（壁纸里环的上下都有）
      const m = 3000, spray = pointCloud(m, true), sa = spray.geometry.attributes, gold = new THREE.Color(1, 0.84, 0.5);
      for (let i = 0; i < m; i++) {
        const r = RING_IN - 0.1 + Math.random() * (RING_OUT - RING_IN + 0.7), ang = Math.random() * Math.PI * 2;
        sa.position.setXYZ(i, Math.cos(ang) * r, (Math.random() - 0.5) * 0.12, Math.sin(ang) * r);
        sa.pcolor.setXYZ(i, gold.r, gold.g, gold.b);
        sa.psize.setX(i, 0.006 + Math.random() ** 3 * 0.025);
        sa.palpha.setX(i, 0.3 + Math.random() * 0.6);
        sa.phase.setX(i, 0.01 + Math.random());
      }
      parts.push(spray);
    }
    for (const o of parts) o.renderOrder = RING_ORDER;
    spinGroup.add(...parts);
    return { cat: b.cat, parts, streaks, sparks, haze: parts.length > 2 ? parts[0] : null, fade: 1 };
  });
}

let focusCat = null; // 图例选中的类别（null = 全部）
let focusConv = null; // 日历上选中的一天（那天的会话）：只亮那天记下的 GAP
const lit = (r) => (focusConv != null ? (r.g.encounters || []).some((e) => e.conversation_id === focusConv)
  : !focusCat || r.cat === focusCat);

// 光点每帧跟着转、跟着筛选亮暗。全景：小（GAP 越多越小），已解决的几乎化进尘埃，今天到期的在呼吸；近景：大、带光晕
const dotColor = new THREE.Color();
function updateDots(t, dt) {
  if (!gapDots) return;
  const pulse = 0.5 + 0.5 * Math.sin(t * 2.4), m = near.m, n = Math.max(1, rockData.length);
  const fullSize = 0.24 * Math.min(1, Math.max(0.4, Math.sqrt(80 / n)));
  const a = gapDots.geometry.attributes;
  rockData.forEach((r, i) => {
    r.ang += dt * (0.03 / Math.sqrt(r.rad)); // 内圈转得快；整体很慢，显得稳
    const want = lit(r) ? 1 : 0;
    if (r.fade !== want) r.fade = want > r.fade ? Math.min(1, r.fade + dt * 3) : Math.max(0, r.fade - dt * 3);
    a.position.setXYZ(i, Math.cos(r.ang) * r.rad, r.y, Math.sin(r.ang) * r.rad);
    dotColor.set(r.color).multiplyScalar(near.light ? 0.8 : 1);
    a.pcolor.setXYZ(i, dotColor.r, dotColor.g, dotColor.b);
    const lift = (focusCat || focusConv != null) && want ? 1.4 : 1; // 选中的这一类（这一天）稍微大一点
    const breathe = r.due ? 1 + 0.35 * pulse : 1; // 今天到期的一胀一缩
    const full = fullSize * (r.solved ? 0.4 : 0.8 + 0.05 * r.seen) * breathe;
    const close = (0.07 + 0.006 * r.seen) * (r.due ? 1 + 0.25 * pulse : 1);
    a.psize.setX(i, lerp(full, close, m) * lift);
    const alphaFull = r.solved ? 0.35 : r.due ? 0.85 + 0.15 * pulse : 0.7 + 0.3 * r.stab;
    a.palpha.setX(i, lerp(alphaFull, 0.45 + 0.55 * r.stab, m) * (0.06 + 0.94 * r.fade));
  });
  for (const k of ["position", "pcolor", "psize", "palpha"]) a[k].needsUpdate = true;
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
  const r = RING_OUT + 0.1;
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
// 近景的镜头：对准星球中心，从环面斜上方看（elev 越小环越扁），绕视线歪一个角度（roll）让环斜着横穿屏幕，
// 再把整幅画面往右上挪（ox、oy：屏幕宽高的比例），星球就只在左边露出一大块。
// 方位角不固定：沿用切换那一刻全景镜头所在的方向，过渡时镜头只往里推、略微压低、慢慢歪过去，不绕着星球转
const NEAR = { dist: 2.6, elev: 0.3, roll: 0.7, ox: 0.47, oy: 0.04 };
const upWorld = new THREE.Vector3(0, 1, 0), ringNormal = new THREE.Vector3(), lookPt = new THREE.Vector3(), tmpUp = new THREE.Vector3();
const ringQuat = new THREE.Quaternion(), ringQuatInv = new THREE.Quaternion();
const easeInOut = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
// 全景镜头在环自己的坐标里的方位、仰角、距离
function fullInRing() {
  const p = tmpV.set(Math.sin(view.yaw) * Math.cos(view.pitch), Math.sin(view.pitch), Math.cos(view.yaw) * Math.cos(view.pitch))
    .multiplyScalar(view.dist).applyQuaternion(ringQuatInv);
  return { az: Math.atan2(p.x, p.z), el: Math.asin(p.y / p.length()), dist: p.length() };
}
function placeCamera() {
  ringGroup.updateMatrixWorld();
  ringQuat.setFromRotationMatrix(ringGroup.matrixWorld);
  ringQuatInv.copy(ringQuat).invert();
  const m = easeInOut(near.m), f = fullInRing();
  if (m <= 0) near.az = f.az; // 在全景里时一直记着方向，切过去就从这个方向推近
  const az = near.az, el = lerp(f.el, NEAR.elev, m), dist = lerp(f.dist, NEAR.dist, m);
  camera.position.set(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).multiplyScalar(dist).applyQuaternion(ringQuat);
  lookPt.set(0, lerp(-0.05 - view.lift, 0, m), 0);
  ringNormal.set(0, 1, 0).applyQuaternion(ringQuat);
  const fwd = tmpV.copy(lookPt).sub(camera.position).normalize();
  camera.up.lerpVectors(upWorld, ringNormal, m).normalize().applyAxisAngle(fwd, NEAR.roll * m);
  camera.lookAt(lookPt);
  if (m <= 0) { if (camera.view?.enabled) camera.clearViewOffset(); return; }
  const W = innerWidth, H = innerHeight;
  camera.setViewOffset(W, H, NEAR.ox * W * m, (NEAR.oy * H - view.lift * H * 0.18) * m, W, H);
}
// 太阳跟着镜头走（从镜头的左上方照过来）：不管从哪个方向看，星球都是亮面朝着你、边上一道暗
const lightDir = new THREE.Vector3();
function placeLight() {
  lightDir.set(-0.95, 0.5, 0.12).applyQuaternion(camera.quaternion).multiplyScalar(8);
  light.position.copy(lightDir);
}

// ---------- 文字 ----------
function applyUi(off) {
  document.body.classList.toggle("ui-off", off);
  $("#ui-toggle").setAttribute("aria-pressed", String(off));
  $("#ui-toggle").setAttribute("aria-label", off ? "显示文字、换看法" : "看法、隐藏文字");
}
try { applyUi(localStorage.getItem("solarUiOff") === "1"); } catch {}
// 小眼睛：点一下出一个小菜单——换一种看法（近景 / 全景），或者隐藏文字只看土星
function setView(mode, animate = true) {
  near.target = mode === "near" ? 1 : 0;
  if (!animate) near.m = near.target;
  document.body.dataset.view = mode;
  try { localStorage.setItem("saturnView", mode); } catch {}
}
try { setView(localStorage.getItem("saturnView") === "near" ? "near" : "full", false); } catch { setView("full", false); }
function toggleViewMenu(open = !$("#view-menu").classList.contains("open")) {
  $("#view-menu").classList.toggle("open", open);
  $("#ui-toggle").setAttribute("aria-expanded", String(open));
  if (!open) return;
  const isNear = near.target === 1, off = document.body.classList.contains("ui-off");
  $("#vm-view").querySelector("b").textContent = isNear ? "全景" : "近景";
  $("#vm-view").querySelector("small").textContent = isNear ? "整颗土星，石头绕着转" : "贴近星环，GAP 是环里的光点";
  $("#vm-ui").querySelector("b").textContent = off ? "显示文字" : "隐藏文字";
}
$("#ui-toggle").addEventListener("click", (e) => { e.stopPropagation(); toggleViewMenu(); });
$("#vm-view").addEventListener("click", () => {
  toggleViewMenu(false);
  tell({ type: "saturn:haptic", kind: "tick" });
  closeCard();
  setView(near.target === 1 ? "full" : "near");
});
$("#vm-ui").addEventListener("click", () => {
  toggleViewMenu(false);
  const off = !document.body.classList.contains("ui-off");
  applyUi(off);
  try { localStorage.setItem("solarUiOff", off ? "1" : ""); } catch {}
});
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest("#view-menu, #ui-toggle")) toggleViewMenu(false);
}, true);
$("#legend").innerHTML = [...CATEGORIES, ["已解决", "#a49aa8"]]
  .map(([c, col]) => `<button type="button" data-cat="${c}" aria-pressed="false"><i style="background:${col}"></i>${c}</button>`).join("");
$("#legend").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-cat]");
  if (!b) return;
  pickCategory(focusCat === b.dataset.cat ? null : b.dataset.cat); // 再点一下同一类：恢复全部
});
function pickCategory(cat) {
  focusCat = cat;
  tell({ type: "saturn:haptic", kind: "tick" });
  focusConv = null;
  $("#legend").classList.toggle("picking", !!focusCat);
  for (const x of $("#legend").querySelectorAll("button")) {
    x.classList.toggle("on", x.dataset.cat === focusCat);
    x.setAttribute("aria-pressed", String(x.dataset.cat === focusCat));
  }
}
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
  near.vel = 0;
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
  if (pointer.axis === "rotate" && near.target === 1) {
    const dx = e.clientX - pointer.x, dy = e.clientY - pointer.y, now = performance.now(), dtp = Math.max(8, now - pointer.t) / 1000;
    const d = (dx - dy * 0.6) * 0.004; // 环是斜的：顺着环的方向拖（往右或往上）都算往前转
    near.spinT += d;
    near.vel = near.vel * 0.6 + (d / dtp) * 0.4;
    pointer.t = now;
  } else if (pointer.axis === "rotate") {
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

// 点光点：近景里 32px 以内最近的那颗；全景里光点很小，只认 14px 以内的，没点中就看点在哪道环上，筛出这一类
const tapV = new THREE.Vector3(), tapRay = new THREE.Raycaster(), ringPlane = new THREE.Plane(), tapHit = new THREE.Vector3();
function tap(x, y) {
  const reach = near.target === 1 ? 32 : 14;
  let best = null, bestD = reach;
  spinGroup.updateMatrixWorld();
  for (let i = 0; i < rockData.length; i++) {
    const r = rockData[i];
    if (r.fade < 0.5 || (r.solved && near.target === 0)) continue;
    tapV.set(Math.cos(r.ang) * r.rad, r.y, Math.sin(r.ang) * r.rad).applyMatrix4(spinGroup.matrixWorld).project(camera);
    if (tapV.z > 1) continue;
    const d = Math.hypot((tapV.x + 1) / 2 * innerWidth - x, (1 - tapV.y) / 2 * innerHeight - y);
    if (d < bestD) { bestD = d; best = r; }
  }
  if (best) { tell({ type: "saturn:interact" }); tell({ type: "saturn:haptic", kind: "tick" }); return openGap(best); }
  if (closeCal() || $("#card").classList.contains("open")) return closeCard();
  if (near.target === 1 || !near.bands) return;
  tapRay.setFromCamera(new THREE.Vector2(x / innerWidth * 2 - 1, 1 - y / innerHeight * 2), camera);
  ringPlane.setFromNormalAndCoplanarPoint(tapV.set(0, 1, 0).applyQuaternion(ringGroup.quaternion), ringGroup.position);
  if (!tapRay.ray.intersectPlane(ringPlane, tapHit)) return;
  const rad = tapHit.length();
  const band = layoutBands(rockData.map((r) => r.g)).find((b) => rad >= b.r0 - 0.02 && rad <= b.r0 + b.w + 0.02);
  if (band) pickCategory(focusCat === band.cat ? null : band.cat);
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
const tmpRes = new THREE.Vector2();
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
  // 两种看法之间：约 1.4 秒飞过去
  if (near.m !== near.target) {
    near.m = near.target > near.m ? Math.min(1, near.m + dt / (reduce ? 0.3 : 1.4)) : Math.max(0, near.m - dt / (reduce ? 0.3 : 1.4));
  }
  if (near.bands) {
    const res = tmpRes.set(innerWidth * renderer.getPixelRatio(), innerHeight * renderer.getPixelRatio());
    for (const b of near.bands) {
      // 图例选了一类：只有那一道亮着；日历选了一天：光丝都暗下去，只剩那天的光点
      const want = focusConv != null ? 0.12 : !focusCat || focusCat === b.cat ? 1 : 0.1;
      b.fade += (want - b.fade) * (1 - Math.exp(-dt * 6));
      b.streaks.material.uniforms.opacity.value = lerp(0.4, 1, near.m) * b.fade; // 全景里光丝淡一些，GAP 光点才看得清
      b.streaks.material.uniforms.res.value.copy(res);
      b.sparks.material.uniforms.opacity.value = lerp(0.6, 1, near.m) * b.fade;
      b.sparks.material.uniforms.scale.value = innerHeight * 0.5;
      b.sparks.material.uniforms.time.value = t;
      for (const o of b.parts) if (o.isPoints && o !== b.sparks) { // 环外的闪点：近景里才明显
        o.material.uniforms.opacity.value = lerp(0.25, 1, near.m) * (focusCat || focusConv != null ? 0.3 : 1);
        o.material.uniforms.time.value = t;
        o.material.uniforms.scale.value = innerHeight * 0.5;
      }
      if (b.haze) b.haze.material.uniforms.opacity.value = lerp(0.16, 0.24, near.m) * b.fade;
    }
  }
  if (gapDots) gapDots.material.uniforms.scale.value = innerHeight * 0.5;
  haze.material.opacity = 1 - near.m; // 星球外面那圈辉光是一张正对屏幕的方图：近景里星球很大，会露出它的边，淡掉
  haze.visible = near.m < 1;
  // 近景：环面里自己慢慢转，手指拖着转、松手带惯性
  if (!pointer.down && Math.abs(near.vel) > 0.01) { near.spinT += near.vel * dt; near.vel *= Math.exp(-dt * 2.6); }
  if (!pointer.down && near.m > 0.5) near.spinT += dt * 0.02 * k;
  near.spin += (near.spinT - near.spin) * (1 - Math.exp(-dt * 6));
  spinGroup.rotation.y = near.spin;
  updateDots(t * k, dt * k);
  if (near.m > 0) view.velX = view.velY = 0;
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
  if (!pointer.down && near.target === 0 && near.m === 0) view.yawT += dt * 0.025 * k; // 没人碰时，镜头自己很慢地绕着转
  placeCamera();
  placeLight();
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
    toggleViewMenu(false);
    clearTimeout(loadTimer);
    closeCard();
    closeCal();
  } else if (e.data.type === "saturn:back") {
    if ($("#view-menu").classList.contains("open")) return toggleViewMenu(false);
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
