// Saturn：GAP 库。环由你的 GAP 组成，一个 GAP 一块石头——颜色是类别，越亮记得越牢，今天到期的在发光。
// 右上角小眼睛中可切换全景、近景和独立星图。
// 近景——贴近星环，星球只露出一角，斜着的环横穿屏幕，环由一道道彩色光丝和细尘组成，GAP 是其中更亮的光点。
// 底部图例点一类：这一类亮着，其他的隐下去。右上角进 GAP 列表、库状态。
// 在 App 里从首页左划进来（嵌在 iframe 里，背景透明，底下是 Iris 的雾）。
// 手指按在土星或环上：左右拖动转它，上下拖动换俯仰。按在旁边的星空里往右拖（或从屏幕左边那一条往右拖）：翻回 Iris，
// 交给父页面跟手。点石头看那条 GAP。
import * as THREE from "/static/vendor/three.module.min.js";
import { createNearArt, ART, EDGE_GLSL, FLOW } from "/static/saturn-art.js?v=20261021-dust1";

const $ = (s) => document.querySelector(s);
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const embedded = window.parent !== window;
// hosted：放在 App 的「GAP 视图」那一层里（和图谱切换）。外层管图例、日历、标题和按钮，这里只画近景、报告点了哪块石头
const hosted = embedded && new URLSearchParams(location.search).has("hosted");
if (hosted) document.documentElement.classList.add("hosted");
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
  return document.documentElement.dataset.theme === "light";
}
const CATEGORIES = [ // 环从内到外：每个类别一道环带。颜色取自土星壁纸的环：金 → 橙 → 玫红 → 紫 → 蓝 → 青
  ["单词", "#f6c77a"], ["表达", "#f0955a"], ["语法", "#e0607a"], ["语音", "#b65cc0"], ["语篇", "#6f86e6"], ["语用", "#3fbfb2"],
];
const CAT_INDEX = Object.fromEntries(CATEGORIES.map(([c], i) => [c, i]));
CAT_INDEX["发音"] = CAT_INDEX["听力"] = CAT_INDEX["语音"]; // 分类树之前的两类都归语音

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

const ambient = new THREE.AmbientLight(0xffe8dc, 0.35);
scene.add(ambient);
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
const dayDust = new THREE.Color(0xfff2da);
const starMat = new THREE.PointsMaterial({ color: 0xf6e9e1, size: 0.35, sizeAttenuation: true, transparent: true, opacity: 0.55 });
{
  const n = 1400, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const v = new THREE.Vector3().randomDirection().multiplyScalar(120 + Math.random() * 80);
    pos.set([v.x, v.y, v.z], i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  scene.add(new THREE.Points(g, starMat));
}

// 浅色主题近景的天：不是一张平的米色纸，而是一片淡淡的黄昏天——上方偏灰蓝（远、暗一点），
// 右上方太阳那边暖亮，下方落到暖沙色；几团很淡的云雾。全景和深色一样透出主界面的背景；镜头往里飞的前半程这片天慢慢铺上来，
// 近景的环层出现之前已经铺满（环层按屏幕位置取同一张图做底），所以看不出接缝。
// 同一张画布做两份贴图：铺天的那层按 sRGB 解码，近景着色器直接拿原值
const daySkyCanvas = (() => {
  const c = Object.assign(document.createElement("canvas"), { width: 256, height: 512 });
  const x = c.getContext("2d");
  const v = x.createLinearGradient(0, 0, 0, 512);
  v.addColorStop(0, "#b7bccb"); v.addColorStop(0.42, "#d3d0d0"); v.addColorStop(1, "#ddcfc1");
  x.fillStyle = v; x.fillRect(0, 0, 256, 512);
  const sun = x.createRadialGradient(236, 70, 0, 236, 70, 300);
  sun.addColorStop(0, "rgba(250, 236, 214, .85)"); sun.addColorStop(0.45, "rgba(244, 226, 204, .32)"); sun.addColorStop(1, "rgba(244, 226, 204, 0)");
  x.fillStyle = sun; x.fillRect(0, 0, 256, 512);
  let r = 11;
  const rand = () => ((r = (r * 9301 + 49297) % 233280) / 233280);
  x.filter = "blur(14px)";
  for (let i = 0; i < 26; i++) { // 云雾：亮的偏暖、暗的偏灰紫，都很淡
    const px = rand() * 256, py = rand() * 512, pr = 30 + rand() * 70, warm = rand() < 0.55;
    const g = x.createRadialGradient(px, py, 0, px, py, pr);
    g.addColorStop(0, warm ? "rgba(255, 240, 225, .16)" : "rgba(150, 140, 168, .10)");
    g.addColorStop(1, "rgba(0, 0, 0, 0)");
    x.fillStyle = g; x.fillRect(0, 0, 256, 512);
  }
  x.filter = "none";
  const edge = x.createRadialGradient(150, 230, 120, 128, 256, 330); // 四角略暗，有纵深
  edge.addColorStop(0, "rgba(80, 70, 80, 0)"); edge.addColorStop(1, "rgba(80, 70, 80, .16)");
  x.fillStyle = edge; x.fillRect(0, 0, 256, 512);
  return c;
})();
const daySky = new THREE.CanvasTexture(daySkyCanvas);
daySky.colorSpace = THREE.SRGBColorSpace;
const daySkyRaw = new THREE.CanvasTexture(daySkyCanvas);
daySkyRaw.colorSpace = THREE.NoColorSpace;
const skyScene = new THREE.Scene(), skyCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
const skyMat = new THREE.MeshBasicMaterial({ map: daySky, transparent: true, opacity: 0, depthTest: false, depthWrite: false });
skyScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), skyMat));

// ---------- 土星 ----------
// 表面：scripts/saturn_lab/make_bands.py 生成的展开图（层级分明、互相交错起伏的纬度带，北极六边形）；远近景共享同一套云层结构
function bandsTexture() {
  const t = new THREE.TextureLoader().load("/static/saturn-bands.jpg?v=20261020-clouds5");
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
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
const artLightMap = new THREE.TextureLoader().load("/static/saturn-near-planet.jpg?v=20261021-dust1");
artLightMap.colorSpace = THREE.NoColorSpace;
const artMatte = new THREE.TextureLoader().load("/static/saturn-near-matte.png?v=20261021-dust1"); // 近景里星球露出来的部分（被前环挡住的是 0）
artMatte.colorSpace = THREE.NoColorSpace;
const planetArt = {
  artLight: { value: artLightMap }, artMatte: { value: artMatte }, artBlend: { value: 0 }, artRing: { value: 0 }, artDaylight: { value: 0 },
  artXf: { value: new THREE.Vector3(1, 0, 0) }, artScreen: { value: new THREE.Vector3(1, 1, 1) },
};
function softEdge(mat, width = 0.5) {
  mat.transparent = true;
  mat.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, planetArt);
    sh.fragmentShader = `uniform sampler2D artLight, artMatte;
      uniform float artBlend, artRing, artDaylight; uniform vec3 artXf, artScreen;\n${EDGE_GLSL}\n` + sh.fragmentShader;
    sh.fragmentShader = sh.fragmentShader.replace("#include <dithering_fragment>", `#include <dithering_fragment>
      float facingSoft = abs(dot(normalize(normal), normalize(vViewPosition)));
      gl_FragColor.a *= smoothstep(0.0, mix(${width.toFixed(2)},.035,artBlend), facingSoft);
      vec2 artP = vec2(gl_FragCoord.x/artScreen.z,artScreen.y-gl_FragCoord.y/artScreen.z);
      artP = (artP-artXf.yz)/(artXf.x*artScreen.x);
      if (artBlend > 0.0 && artP.x >= 0.0 && artP.x <= 1.0 && artP.y >= 0.0 && artP.y <= 2.1704) {
        vec3 sideLight = texture2D(artLight,vec2(artP.x,1.0-artP.y/2.1704)).rgb*2.0;
        sideLight = mix(sideLight,max(sideLight,vec3(.46,.40,.37)),artDaylight); // 浅色：阴影只抬一点（天光是冷的），暖一点，仍有体积
        vec3 surfaceColor = sRGBTransferOETF(vec4(diffuseColor.rgb,1.0)).rgb;
        gl_FragColor.rgb = mix(gl_FragColor.rgb,sideLight*surfaceColor,artBlend);
      }
      if (artDaylight > 0.5 && artRing > 0.0) {
        // 浅色：前面那段环浮现多少，就把它后面那块球面盖掉多少，过渡途中不会透出星球的下半圆。
        // 按近景的几何（遮罩、图外用解析的窗口）来盖，不管环层此刻在图边化开了多少——图还没铺到的下方也不露出球
        bool inArt = artP.x >= 0.0 && artP.x <= 1.0 && artP.y >= 0.0 && artP.y <= 2.1704;
        float vis = inArt ? texture2D(artMatte,vec2(artP.x,1.0-artP.y/2.1704)).r : sphereWindow(artP);
        gl_FragColor.a *= mix(1.0, vis, artRing);
      }`);
  };
  return mat;
}
const planet = new THREE.Mesh(new THREE.SphereGeometry(0.62, 96, 64),
  softEdge(new THREE.MeshStandardMaterial({ map: bandsTexture(), roughness: 0.9 }), 0.25)); // 真实土星的纬度带（与近景同一套云层）
// 自转轴和环面垂直（北极朝着环面的法线），绕自己的轴慢慢转
const planetAxis = new THREE.Group();
planetAxis.rotation.set(0.22, 0, -0.12); // 和环一样的倾斜
planetAxis.add(planet);
scene.add(planetAxis);
// Write the sphere depth in the opaque pass, independently of transparent sorting.
// The visible sphere keeps its soft edge; front ring fragments pass depth, rear ones fail.
const planetDepth = new THREE.Mesh(planet.geometry, new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: true }));
planetDepth.renderOrder = -2;
planetAxis.add(planetDepth);
const haze = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture("rgba(242, 201, 154, .35)", "rgba(242, 201, 154, .08)"),
  transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending }));
haze.scale.set(2.1, 2.1, 1);
haze.renderOrder = -1; // 先画辉光，星球化开的边缘融进光里
scene.add(haze);
// 浅色全景：浅底上“加亮”的光点看不出亮。反过来——星球和环后面垫一层很淡的暖灰紫暮色，
// 环上的细尘用奶白的亮点，比周围亮，才像在发光（深色主题是黑底衬亮点，这里是暮色衬亮点）
const dayGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture("rgba(70, 52, 62, .55)", "rgba(70, 52, 62, .36)"),
  transparent: true, depthWrite: false, depthTest: false }));
dayGlow.scale.set(4.2, 4.2, 1);
dayGlow.renderOrder = -1;
scene.add(dayGlow);

// ---------- 环：一个 GAP 一块石头 ----------
// 星球和环都是半透明的，three.js 按“离镜头多远”排先后，而它们的中心是同一个点，顺序会随角度来回跳：
// 环先画的话，后画的星球会把整道环盖住（近处那段也像跑到了星球后面）。固定先画星球、再画环，
// 环自己和星球比深度：近的一侧挡在星球前面，远的一侧被星球挡住
const RING_ORDER = 1;
const ringGroup = new THREE.Group();
ringGroup.rotation.set(0.22, 0, -0.12);
scene.add(ringGroup);
const spinGroup = new THREE.Group(); // 环面里的转动：近景里手指拖着转的就是它（环面的角度不变）
ringGroup.add(spinGroup);
// signature 从 null 开始：新账号一个 GAP 都没有时签名是 ""，也要建一次环（细尘跟着环一起建），不然全景空空的
let rocks = null, dust = null, rockData = [], signature = null;
const RING_IN = 0.8, BAND = 0.11, RING_OUT = RING_IN + BAND * 6; // 6 道类别环带，从内到外连在一起

function buildRing(gaps) {
  if (rocks) { spinGroup.remove(rocks); rocks.geometry.dispose(); rocks.material.dispose(); }
  const now = Date.now();
  // 不再区分已解决：GAP 库已经不分学习中 / 已解决，每个 GAP 都在自己类别那道环里、同一个样子
  rockData = gaps.map((g) => {
    const band = CAT_INDEX[g.category] ?? 1;
    const ang = Math.random() * Math.PI * 2;
    const rad = RING_IN + band * BAND + (0.05 + Math.random() * 0.9) * BAND;
    const due = g.status === "active" && (!g.due_at || new Date(g.due_at).getTime() <= now);
    const seen = Math.min(6, g.encounters?.length || 1);
    const stab = g.stability ? Math.min(1, Math.log2(1 + g.stability) / 6) : 0.3;
    return { g, ang, rad, y: (Math.random() - 0.5) * 0.025, size: 0.012 + seen * 0.003,
      spin: Math.random() * 2 - 1, due, stab, color: CATEGORIES[band][1], cat: CATEGORIES[band][0],
      vary: 0.8 + Math.random() * 0.45, fade: 1,
      artU: ART.edges[band] + (0.08 + Math.random() * 0.84) * (ART.edges[band + 1] - ART.edges[band]), // 近景那幅“画”里的位置
      artA: Math.random() * Math.PI * 2 }; // vary：光点大小各不相同；fade：1 正常，选了别的类别时慢慢隐到很淡
  });
  const geo = new THREE.SphereGeometry(1, 16, 12); // 圆润的小球（之前的 20 面体看上去是六边形）
  const mat = new THREE.MeshStandardMaterial({ roughness: 0.55, metalness: 0.05 });
  rocks = new THREE.InstancedMesh(geo, mat, Math.max(1, rockData.length));
  rocks.count = rockData.length;
  const c = new THREE.Color();
  rockData.forEach((r, i) => rocks.setColorAt(i, rockColor(r, c)));
  spinGroup.add(rocks);
  buildGlowDots();
  art.setGaps(rockData); // 近景里每个 GAP 是一颗彩色碎石，跟着环转
  if (!dust) { // 环上的细尘，让它远看也像一道环
    const n = 3000, pos = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const a = Math.random() * Math.PI * 2, r = RING_IN + Math.random() * BAND * 6;
      pos.set([Math.cos(a) * r, (Math.random() - 0.5) * 0.02, Math.sin(a) * r], i * 3);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    dust = new THREE.Points(g, new THREE.PointsMaterial({ color: 0xf2d6bd, size: 0.006, transparent: true, opacity: 0.32, depthWrite: false }));
    dust.renderOrder = RING_ORDER;
    spinGroup.add(dust);
  }
  // Real GAPs always remain; only decorative dust fills the remaining density budget.
  dust.geometry.setDrawRange(0, Math.max(0, 3000 - rockData.length));
}

// ---------- 近景：光丝、细尘、GAP 光点 ----------
// 圆点粒子：每个点自己的大小、颜色、透明度；中间实、边缘化开
function pointMaterial(additive, crisp = false) {
  return new THREE.ShaderMaterial({
    uniforms: { scale: { value: innerHeight * 0.5 }, opacity: { value: 0 }, time: { value: 0 } },
    vertexShader: `attribute float psize; attribute vec3 pcolor; attribute float palpha; attribute float phase;
      varying vec3 vColor; varying float vAlpha; uniform float scale; uniform float time;
      void main() {
        vColor = pcolor;
        vAlpha = palpha * (phase > 0.0 ? 0.6 + 0.4 * sin(time * (0.7 + fract(phase * 7.3) * 1.8) + phase * 6.283) : 1.0);
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        // GAP 光点（crisp）：psize 是在近景基准距离上的 CSS 像素，远小近大；不小于 2.2 像素（远处的也看得见、点得中），
        // 最多放大到 1.6 倍（贴着镜头的那几颗不会变成大圆片，和尘埃不协调）
        gl_PointSize = ${crisp ? "clamp(psize * scale * 2.6 / -mv.z, 2.2 * scale, psize * scale * 1.6)" : "max(1.0, psize * scale / -mv.z)"};
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: `uniform float opacity; varying vec3 vColor; varying float vAlpha;
      void main() {
        float d = length(gl_PointCoord - 0.5) * 2.0;
        if (d > 1.0) discard;
        ${crisp ? `float aa = max(fwidth(d), 0.02);
        float coverage = 1.0 - smoothstep(1.0 - aa, 1.0, d);
        gl_FragColor = vec4(mix(vColor, vec3(1.0), 0.12), coverage * vAlpha * opacity); // GAP 是彩色的：只掺一点白提亮`
        : `float core = smoothstep(0.32, 0.0, d), halo = pow(1.0 - d, 2.2) * 0.55;
        gl_FragColor = vec4(mix(vColor, vec3(1.0), core * 0.55), (core + halo) * vAlpha * opacity);`}
      }`,
    extensions: { derivatives: true },
    transparent: true, depthWrite: false, depthTest: true, blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
  });
}
function pointCloud(n, additive, crisp = false) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
  g.setAttribute("pcolor", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
  g.setAttribute("psize", new THREE.BufferAttribute(new Float32Array(n), 1));
  g.setAttribute("palpha", new THREE.BufferAttribute(new Float32Array(n), 1));
  g.setAttribute("phase", new THREE.BufferAttribute(new Float32Array(n), 1));
  const p = new THREE.Points(g, pointMaterial(additive, crisp));
  p.frustumCulled = false;
  return p;
}
const near = { m: 0, target: 0, light: false, bands: null, glow: null, spin: 0, spinT: 0, vel: 0, az: 0 };
// 细带：每个点沿着弧的切线方向，在屏幕上往两边各推开半个线宽；边缘透明度平滑地落到 0
function ribbonMaterial(color, additive) {
  return new THREE.ShaderMaterial({
    uniforms: { color: { value: color }, opacity: { value: 0 }, res: { value: new THREE.Vector2(1, 1) }, width: { value: 2.0 } },
    vertexShader: `attribute vec3 tangent3; attribute float side; attribute float salpha;
      uniform vec2 res; uniform float width; varying float vSide; varying float vAlpha;
      void main() {
        vec4 a = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        vec4 b = projectionMatrix * modelViewMatrix * vec4(position + tangent3 * 0.01, 1.0);
        vec2 sa = a.xy / a.w * res, sb = b.xy / b.w * res;
        vec2 dir = normalize(sb - sa + 1e-6);
        vec2 n = vec2(-dir.y, dir.x);
        a.xy += n * side * width / res * a.w;
        gl_Position = a;
        vSide = side; vAlpha = salpha;
      }`,
    fragmentShader: `uniform vec3 color; uniform float opacity; varying float vSide; varying float vAlpha;
      void main() {
        float edge = 1.0 - smoothstep(0.25, 1.0, abs(vSide));
        gl_FragColor = vec4(color, edge * vAlpha * opacity);
      }`,
    transparent: true, depthWrite: false, side: THREE.DoubleSide,
    blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
  });
}
const ringRadius = (band) => RING_IN + band * BAND;
// 光丝：按类别分道，每道是那一类的颜色（和底部图例一致）；细尘一律是暖白色的星星点点，
// 彩色的点就只有 GAP——一眼分得出。每道单独一层，图例选了某一类时只有那一道亮着
function buildNearRing() {
  near.light = lightTheme();
  const additive = !near.light;
  const tint = (hex, k) => new THREE.Color(hex).multiplyScalar(k);
  const bands = CATEGORIES.map(([cat, col], i) => ({ cat, col, r0: ringRadius(i), w: BAND, share: 1 }));
  const total = bands.reduce((n, b) => n + b.share, 0);
  near.bands = bands.map((b) => {
    // 光丝：很多段细弧，长短不一，两头淡。画成在屏幕上约 1.6 像素宽的细带，两边自己化开（着色器里抗锯齿），
    // 不靠多重采样——那个太费 GPU，而 1 像素的硬线会有锯齿
    const arcs = Math.round(1440 * b.share / total), seg = 96, c = tint(b.col, near.light ? 0.62 : 1);
    const pos = [], tan = [], side = [], alpha = [], index = [];
    for (let i = 0; i < arcs; i++) {
      const r = b.r0 + Math.random() * b.w, a0 = Math.random() * Math.PI * 2, len = 0.3 + Math.random() * 1.6;
      const bright = 0.5 + Math.random() * 0.5, y = (Math.random() - 0.5) * 0.012, base = pos.length / 3;
      for (let k = 0; k <= seg; k++) {
        const t = k / seg, ang = a0 + t * len, al = Math.min(1, t / 0.08, (1 - t) / 0.08) * (0.65 + 0.35 * Math.sin(t * Math.PI)) * bright * (near.light ? 0.8 : 0.85);
        for (const sd of [-1, 1]) {
          pos.push(Math.cos(ang) * r, y, Math.sin(ang) * r);
          tan.push(-Math.sin(ang), 0, Math.cos(ang));
          side.push(sd);
          alpha.push(al);
        }
        if (k < seg) {
          const v = base + k * 2;
          index.push(v, v + 1, v + 2, v + 1, v + 3, v + 2);
        }
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute("tangent3", new THREE.Float32BufferAttribute(tan, 3));
    g.setAttribute("side", new THREE.Float32BufferAttribute(side, 1));
    g.setAttribute("salpha", new THREE.Float32BufferAttribute(alpha, 1));
    g.setIndex(index);
    const streaks = new THREE.Mesh(g, ribbonMaterial(c, additive));
    streaks.frustumCulled = false;
    // 细尘：暖白色的小亮点，大小不一（远小近大由透视自然给出），一部分轻轻闪；不能点
    const n = Math.round(16000 * b.share / total), sparks = pointCloud(n, additive), at = sparks.geometry.attributes;
    const sc = near.light ? new THREE.Color(0.55, 0.5, 0.48) : new THREE.Color(1, 0.94, 0.84);
    for (let i = 0; i < n; i++) {
      const r = b.r0 + Math.random() * b.w, ang = Math.random() * Math.PI * 2;
      at.position.setXYZ(i, Math.cos(ang) * r, (Math.random() - 0.5) * 0.02, Math.sin(ang) * r);
      at.pcolor.setXYZ(i, sc.r, sc.g, sc.b);
      at.psize.setX(i, Math.random() < 0.06 ? 0.016 + Math.random() * 0.014 : 0.005 + Math.random() ** 3 * 0.02); // 少量大一点的闪点
      at.palpha.setX(i, 0.35 + Math.random() ** 2 * 0.65);
      at.phase.setX(i, Math.random() < 0.35 ? 0.01 + Math.random() : 0);
    }
    streaks.renderOrder = sparks.renderOrder = RING_ORDER;
    spinGroup.add(streaks, sparks);
    return { cat: b.cat, streaks, sparks, fade: 1 };
  });
}
// GAP 光点：约 3–4 CSS 像素的清晰亮点，只在边缘抗锯齿，没有外围光晕
function buildGlowDots() {
  if (near.glow) { spinGroup.remove(near.glow); near.glow.geometry.dispose(); near.glow.material.dispose(); }
  near.glow = pointCloud(Math.max(1, rockData.length), !lightTheme(), true);
  near.glow.geometry.setDrawRange(0, rockData.length);
  near.glow.renderOrder = RING_ORDER + 1;
  spinGroup.add(near.glow);
}

// 记得越牢越亮；被图例“隐下去”时压到很暗（深色背景上就是半透明的感觉）
const tmpColor = new THREE.Color();
function rockColor(r, c = tmpColor) {
  return c.set(r.color).multiplyScalar((0.55 + 0.45 * r.stab) * (0.1 + 0.9 * r.fade));
}
let focusCat = null; // 图例选中的类别（null = 全部）
let focusConv = null; // 日历上选中的一天（那天的会话）：只亮那天记下的 GAP
const lit = (r) => (focusConv == null || (r.g.encounters || []).some((e) => e.conversation_id === focusConv))
  && (!focusCat || r.cat === focusCat);
// 外层的图例、日历改了筛选：类别直接用；日期换成那天的会话
let filterSeq = 0;
const monthDays = new Map(); // 月份 → 那个月每天的会话（拨日期时一格一格换，同一个月只拉一次）
async function hostFilter({ category = null, day = null } = {}) {
  const seq = ++filterSeq;
  focusCat = category || null;
  let conv = null;
  if (day) {
    conv = -1; // 那天没有会话：什么都不亮
    const month = day.slice(0, 7);
    if (!monthDays.has(month)) monthDays.set(month, fetch(`/api/library/calendar?month=${month}`)
      .then((r) => (r.ok ? r.json() : { days: [] })).then((j) => j.days || []).catch(() => { monthDays.delete(month); return []; }));
    conv = (await monthDays.get(month)).find((x) => x.day === day)?.conversation_id ?? -1;
  }
  if (seq === filterSeq) focusConv = conv;
}

const dummy = new THREE.Object3D();
function updateRocks(t, dt) {
  if (!rocks) return;
  const pulse = 0.5 + 0.5 * Math.sin(t * 2.4);
  const day = lightTheme(); // 浅色：浅底上的小石头要大一点、颜色实一点才看得清
  const sizeFactor = 0.6 * Math.max(0.45, Math.min(1, Math.sqrt(300 / Math.max(1, rockData.length))));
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
    const s = r.size * lift * (0.7 + 0.3 * r.fade) * (r.due && r.fade > 0.5 ? 1 + 0.3 * pulse : 1) * (day ? 1.35 : 1); // 今天到期的在一胀一缩地发光
    dummy.scale.setScalar(s * sizeFactor * (1 - near.m) + 1e-4); // 近景里石头收起来，换成光点
    dummy.updateMatrix();
    rocks.setMatrixAt(i, dummy.matrix);
  });
  rocks.instanceMatrix.needsUpdate = true;
  if (recolor) rocks.instanceColor.needsUpdate = true;
  if (near.glow && near.m > 0) { // 近景的光点：和石头同一个位置
    const a = near.glow.geometry.attributes, c = new THREE.Color();
    rockData.forEach((r, i) => {
      a.position.setXYZ(i, Math.cos(r.ang) * r.rad, r.y, Math.sin(r.ang) * r.rad);
      c.set(r.color).multiplyScalar(near.light ? 0.8 : 1.15); // 比同色的光带亮一点，叠在环上也认得出
      a.pcolor.setXYZ(i, c.r, c.g, c.b);
      const lift = (focusCat || focusConv != null) && lit(r) ? 1.5 : 1;
      a.psize.setX(i, (3.1 + 0.7 * r.stab) * r.vary * (lift > 1 ? 1.15 : 1)); // 和尘埃是一家人：只比大的尘埃略大一点
      a.palpha.setX(i, (0.92 + 0.08 * r.stab) * (0.08 + 0.92 * r.fade));
    });
    for (const k of ["position", "pcolor", "psize", "palpha"]) a[k].needsUpdate = true;
  }
  rocks.material.emissive.set(0xff9f6a).multiplyScalar(day ? 0.06 + 0.08 * pulse : 0.18 + 0.2 * pulse);
}

// ---------- 镜头：绕着土星，很慢地自己转；上下拖动换俯仰 ----------
// 角度分“目标值”和“当前值”：手指只改目标，当前值每帧平滑地追过去（滤掉抖动）
const view = { yaw: 0.4, yawT: 0.4, pitch: 0.62, pitchT: 0.62, velX: 0, velY: 0, dist: 0, lift: 0 };
const EDGE = () => 32; // 左边缘（和外面各页面一样宽）：从这里往右拖拉出菜单，别处横划是转土星

// 土星和环此刻在屏幕上占的地方（环外沿投影成的一圈 + 星球的圆）：手指按在这里面是“抓住它转”
const ringOutline = [], tmpV = new THREE.Vector3();
function onSaturn(x, y) {
  const toScreen = (v) => { v.project(camera); return [(v.x + 1) / 2 * innerWidth, (1 - v.y) / 2 * innerHeight]; };
  ringOutline.length = 0;
  const r = RING_OUT + 0.24;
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
// 对照壁纸调的：镜头差不多悬在环的外沿上方往回看星球，脚下这段环很宽、铺满下半屏，环斜着从右上方扫到左下方，挡在星球下半边前面
const NEAR = { dist: 2.1, elev: Math.asin(.12 / Math.hypot(.68,.73,.12)), roll: 0.4, ox: 0.6, oy: 0 };
// 近景星环遮罩里的星球圆（屏幕宽为单位，y 向下）和轴向，作为同一颗 3D 球的镜头终点。
const ART_PLANET = { cx: -0.5088, cy: 1.4279, r: 1.2143 };
const ART_POLE = Math.atan2(-0.73, -0.68); // 图里环面法线在屏幕上指向左上（y 向下）
const PLANET_R = 0.62;
let nearRoll = 0, nearRollAz = null;
const tmpCam = new THREE.PerspectiveCamera(50, 1, 0.05, 500), tmpA = new THREE.Vector3(), tmpB = new THREE.Vector3();
// 最后那个镜头：距离让星球在屏幕上和图里一样大；歪的角度让环面法线和图里一样指向左上
function nearEnd(az) {
  const W = innerWidth, H = innerHeight, f = (H / 2) / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const rPx = ART_PLANET.r * W;
  const dist = PLANET_R * Math.sqrt(1 + (f / rPx) ** 2);
  if (nearRollAz !== az) {
    const angleAt = (roll) => {
      tmpCam.aspect = W / H; tmpCam.updateProjectionMatrix();
      tmpCam.position.set(Math.sin(az) * Math.cos(NEAR.elev), Math.sin(NEAR.elev), Math.cos(az) * Math.cos(NEAR.elev)).multiplyScalar(dist).applyQuaternion(ringQuat);
      const fwd = tmpA.copy(tmpCam.position).negate().normalize();
      tmpCam.up.set(0, 1, 0).applyQuaternion(ringQuat).applyAxisAngle(fwd, roll);
      tmpCam.lookAt(0, 0, 0); tmpCam.updateMatrixWorld();
      const c = tmpA.set(0, 0, 0).project(tmpCam), n = tmpB.set(0, 0.3, 0).applyQuaternion(ringQuat).project(tmpCam);
      return Math.atan2(-(n.y - c.y) * H, (n.x - c.x) * W); // NDC → actual screen aspect
    };
    let best = 0, err = 9;
    for (let r = -Math.PI; r < Math.PI; r += 0.02) {
      const d = Math.abs(Math.atan2(Math.sin(angleAt(r) - ART_POLE), Math.cos(angleAt(r) - ART_POLE)));
      if (d < err) { err = d; best = r; }
    }
    nearRoll = best; nearRollAz = az;
  }
  // 星球中心在画面中央；把取景窗口挪开，让它落到图里的位置
  return { dist, roll: nearRoll, ox: W / 2 - ART_PLANET.cx * W, oy: H / 2 - ART_PLANET.cy * W };
}
const upWorld = new THREE.Vector3(0, 1, 0), ringNormal = new THREE.Vector3(), lookPt = new THREE.Vector3(), tmpUp = new THREE.Vector3();
const ringQuat = new THREE.Quaternion(), ringQuatInv = new THREE.Quaternion();
const easeInOut = (x) => (x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
const lerp = (a, b, t) => a + (b - a) * t;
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
  const end = m > 0 ? nearEnd(near.az) : null;
  const az = near.az, el = lerp(f.el, NEAR.elev, m), dist = lerp(f.dist, end ? end.dist : NEAR.dist, m);
  camera.position.set(Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).multiplyScalar(dist).applyQuaternion(ringQuat);
  lookPt.set(0, lerp(-0.05 - view.lift, 0, m), 0);
  ringNormal.set(0, 1, 0).applyQuaternion(ringQuat);
  const fwd = tmpV.copy(lookPt).sub(camera.position).normalize();
  camera.up.lerpVectors(upWorld, ringNormal, m).normalize().applyAxisAngle(fwd, (end ? end.roll : 0) * m);
  camera.lookAt(lookPt);
  if (m <= 0) { if (camera.view?.enabled) camera.clearViewOffset(); return; }
  const W = innerWidth, H = innerHeight;
  // 日历打开时的上抬（view.lift）只在全景里抬看的点；近景铺满全屏，不跟着挪，否则整层环会往下坠、露出图边
  camera.setViewOffset(W, H, end.ox * m, end.oy * m, W, H);
}
// 星环层跟随 3D 星球投影缩放和平移，使遮罩圆始终对齐球体。
const xfV = new THREE.Vector3(), XF = { s: 1, tx: 0, ty: 0 };
function planetToArt() {
  const W = innerWidth, H = innerHeight, f = (H / 2) / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  const d = camera.position.length();
  const r = f * PLANET_R / Math.sqrt(Math.max(1e-4, d * d - PLANET_R * PLANET_R));
  xfV.set(0, 0, 0).project(camera);
  const cx = (xfV.x + 1) / 2 * W, cy = (1 - xfV.y) / 2 * H;
  XF.s = r / (ART_PLANET.r * W);
  XF.tx = cx - XF.s * ART_PLANET.cx * W; XF.ty = cy - XF.s * ART_PLANET.cy * W;
  if (near.m >= 1) { XF.s = 1; XF.tx = 0; XF.ty = 0; } // 落定以后严格对齐
  return XF;
}
// 太阳跟着镜头走，从镜头的右上方照过来——和近景那张图一样（右上亮、左下暗），过渡时明暗面不会翻过去
const lightDir = new THREE.Vector3();
function placeLight() {
  lightDir.set(0.68, 0.62, 0.4).applyQuaternion(camera.quaternion).multiplyScalar(8);
  light.position.copy(lightDir);
}

// ---------- 文字 ----------
function applyUi(off) {
  document.body.classList.toggle("ui-off", off);
  $("#ui-toggle").setAttribute("aria-pressed", String(off));
  $("#ui-toggle").setAttribute("aria-label", off ? "显示文字、换看法" : "看法、隐藏文字");
}
try { applyUi(localStorage.getItem("solarUiOff") === "1"); } catch {}
let constellationFrame, planetMode = "full", saturnVisible = !embedded;
const inConstellation = () => document.body.dataset.view === "constellation";

function syncConstellation() {
  const style = getComputedStyle(document.documentElement);
  constellationFrame?.contentWindow?.postMessage({
    type: "constellation:visibility", visible: saturnVisible && inConstellation(),
    sat: style.getPropertyValue("--sat").trim(),
  }, location.origin);
}

function showConstellation() {
  if (!constellationFrame) {
    constellationFrame = document.createElement("iframe");
    constellationFrame.id = "constellation-frame";
    constellationFrame.src = "/static/saturn-constellation.html?v=20261116-star-preset";
    constellationFrame.title = "星图";
    constellationFrame.addEventListener("load", syncConstellation);
    canvas.after(constellationFrame);
  }
  constellationFrame.hidden = false;
  syncConstellation();
}

function setView(mode, animate = true) {
  const leavingConstellation = inConstellation() && mode !== "constellation";
  document.body.dataset.view = mode;
  $("#title").textContent = inConstellation() ? "星图" : "Saturn";
  $("#ui-toggle").setAttribute("aria-label", "视图");
  try { localStorage.setItem("saturnView", mode); } catch {}
  if (inConstellation()) {
    stop();
    clearTimeout(loadTimer);
    if (saturnVisible) showConstellation();
    return;
  }
  if (constellationFrame) constellationFrame.hidden = true;
  syncConstellation();
  planetMode = mode;
  try { localStorage.setItem("saturnPlanetView", mode); } catch {}
  near.target = mode === "near" ? 1 : 0;
  // Spend extra pixels only on the close-up's thin curves, without enabling MSAA.
  const ratio = Math.min(devicePixelRatio || 1, near.target ? 3 : 1.5); // 静态近景贴图按设备像素显示；全景保留原性能上限
  if (renderer.getPixelRatio() !== ratio) { renderer.setPixelRatio(ratio); resize(); }
  if (!animate) near.m = near.target;
  // （3D 的近景光丝不再用：过渡只留一套环）
  if (saturnVisible) start();
  if (leavingConstellation && saturnVisible) load().catch(console.warn);
}

const otherPlanetView = () => planetMode === "near" ? "full" : "near";
function labelPlanetView(selector, mode) {
  const button = $(selector);
  button.querySelector("b").textContent = mode === "full" ? "全景" : "近景";
  button.querySelector("small").textContent = mode === "full" ? "整颗土星，石头绕着转" : "贴近星环，GAP 是环里的光点";
}
function toggleViewMenu(open = !$("#view-menu").classList.contains("open")) {
  $("#view-menu").classList.toggle("open", open);
  $("#ui-toggle").setAttribute("aria-expanded", String(open));
  if (!open) return;
  const off = document.body.classList.contains("ui-off");
  labelPlanetView("#vm-view", inConstellation() ? planetMode : otherPlanetView());
  $("#vm-planet-alt").hidden = !inConstellation();
  labelPlanetView("#vm-planet-alt", otherPlanetView());
  $("#vm-constellation").hidden = inConstellation();
  $("#vm-ui").querySelector("b").textContent = off ? "显示文字" : "隐藏文字";
}
$("#ui-toggle").addEventListener("click", (e) => { e.stopPropagation(); toggleViewMenu(); });
function changeView(mode) {
  toggleViewMenu(false);
  tell({ type: "saturn:haptic", kind: "tick" });
  closeCard();
  closeCal();
  setView(mode);
}
$("#vm-view").addEventListener("click", () => changeView(inConstellation() ? planetMode : otherPlanetView()));
$("#vm-planet-alt").addEventListener("click", () => changeView(otherPlanetView()));
$("#vm-constellation").addEventListener("click", () => changeView("constellation"));
$("#vm-ui").addEventListener("click", () => {
  toggleViewMenu(false);
  const off = !document.body.classList.contains("ui-off");
  applyUi(off);
  try { localStorage.setItem("solarUiOff", off ? "1" : ""); } catch {}
});
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest("#view-menu, #ui-toggle")) toggleViewMenu(false);
}, true);
$("#legend").innerHTML = CATEGORIES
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
        pointer.axis = embedded && sideways && pointer.sx < EDGE() ? "nav" : "rotate"; // 全景、近景一样：只有从左边那三成起手往右划才回 Iris
    if (pointer.axis === "nav") tell({ type: "saturn:drag-start", x: pointer.ssx, y: pointer.ssy });
  }
  if (pointer.axis === "nav") tell({ type: "saturn:drag", x: e.screenX, y: e.screenY }); // 屏幕坐标：这一层自己在跟着挪
  if (pointer.axis === "rotate" && near.target === 1) {
    const dx = e.clientX - pointer.x, dy = e.clientY - pointer.y, now = performance.now(), dtp = Math.max(8, now - pointer.t) / 1000;
    const d = (dx - dy * 0.6) * 0.0016; // 环是斜的：顺着环的方向拖（往右或往上）都算往前转；转得慢，显得稳
    near.spinT += d;
    near.vel = Math.max(-0.35, Math.min(0.35, near.vel * 0.6 + (d / dtp) * 0.4)); // 甩得再快也有上限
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

// 底部图例上面有一条看不见的线：线以下是图例（点类别），线以上才是能点的 GAP。
// 环铺满了下半屏，没有这条线的话，点图例时容易点开它旁边的 GAP，点 GAP 时也容易点到图例
const legendLine = () => $("#legend").getBoundingClientRect().top - 8;
function tap(x, y) {
  if (!rocks) return;
  const line = legendLine();
  if (y >= line) return void (closeCal() || closeCard());
  if (artFade > 0.5) { // 近景：点在“画”上的 GAP 点
    let hit = null, hitD = 28;
    for (const r of rockData) {
      if (r.fade < 0.5 || r.sHidden || r.sy >= line) continue;
      const d = Math.hypot(r.sx - x, r.sy - y);
      if (d < hitD) { hitD = d; hit = r; }
    }
    if (hit) { tell({ type: "saturn:interact" }); tell({ type: "saturn:haptic", kind: "tick" }); return pickGap(hit); }
    return void (closeCal() || closeCard());
  }
  // 石头很小：投影到屏幕上，点到 32px 以内最近的那块就算（线以下的不算）
  const m = new THREE.Matrix4(), v = new THREE.Vector3();
  let best = null, bestD = 32;
  for (let i = 0; i < rockData.length; i++) {
    if (rockData[i].fade < 0.5) continue;
    rocks.getMatrixAt(i, m);
    v.setFromMatrixPosition(m).applyMatrix4(rocks.matrixWorld).project(camera);
    if (v.z > 1) continue;
    const sx = (v.x + 1) / 2 * innerWidth, sy = (1 - v.y) / 2 * innerHeight;
    if (sy >= line) continue;
    const d = Math.hypot(sx - x, sy - y);
    if (d < bestD) { bestD = d; best = i; }
  }
  if (best != null) { tell({ type: "saturn:interact" }); tell({ type: "saturn:haptic", kind: "tick" }); pickGap(rockData[best]); }
  else if (!closeCal()) closeCard();
}

// ---------- 卡片 ----------
// 在 App 的 GAP 视图里：交给外层打开和图谱同一张卡片详情；单独打开土星时用这里自己的小卡片
function pickGap(r) {
  if (hosted) return tell({ type: "saturn:open-gap", gapId: r.g.id, unitId: r.g.unit?.id ?? r.g.unit_id });
  openGap(r);
}
function closeCard() { $("#card").classList.remove("open"); }
$("#card .close").addEventListener("click", closeCard);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function openGap(r) {
  const g = r.g;
  const due = g.due_at ? new Date(g.due_at) : null;
  const days = due ? Math.round((due - Date.now()) / 86400000) : 0;
  // 不标“已解决”之类的状态（GAP 库也不分了）；只在有复习安排时说一句什么时候复习
  const next = r.due ? "今天到期，可以复习了" : g.status === "active" ? `${Math.max(1, days)} 天后复习` : "";
  $("#card-body").innerHTML = `<div class="tag">${esc(g.category)} · ${esc(g.label)}</div>
    <h2>${esc(g.unit.display)}${g.unit.sense ? `<span style="font-size:16px;font-style:normal">（${esc(g.unit.sense)}）</span>` : ""}</h2>
    <p>${esc(g.recall_question)}</p><p>${esc(g.answer)}</p>
    <div class="meta">${next ? `${esc(next)} · ` : ""}遇到 ${g.encounters?.length || 1} 次${g.stability ? ` · 记得住约 ${Math.max(1, Math.round(g.stability))} 天` : ""}</div>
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
let running = false, frameId = 0, last = performance.now(), loadTimer = 0;
// 近景星环随镜头推近浮现；3D 星球始终保留，沿用同一纹理坐标与自转时钟。
const art = createNearArt(renderer);
let artFade = 0;
function frame(now) {
  if (!running) return;
  const t = now / 1000, dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const k = reduce ? 0.2 : 1;
  const daylight = lightTheme();
  ambient.intensity = daylight ? .65 : .35;
  light.intensity = daylight ? 1.8 : 2.2;
  haze.visible = !daylight;
  dayGlow.visible = daylight && near.m < 0.6;
  dayGlow.material.opacity = (1 - THREE.MathUtils.smoothstep(near.m, 0.1, 0.5));
  haze.material.opacity = 1 - THREE.MathUtils.smoothstep(near.m, .3, .6);
  const skyIn = daylight ? THREE.MathUtils.smoothstep(near.m, 0, 0.33) : 0; // 近景的天：环层出现（near.m 0.35）之前铺满
  skyMat.opacity = skyIn;
  starMat.color.set(daylight ? 0xffffff : 0xf6e9e1); starMat.opacity = daylight ? 0.7 * skyIn : 0.55;
  if (dust) daylight ? dust.material.color.set(0xfff8ec).lerp(dayDust, skyIn) : dust.material.color.set(0xf2d6bd); // 浅色全景：主界面的浅底上用暖灰金
  for (const n of nebulae) { // 星云很慢地漂移、呼吸
    const d = n.userData;
    n.position.set(d.base.x + Math.sin(t * 0.03 + d.phase) * 3, d.base.y + Math.cos(t * 0.025 + d.phase) * 2, d.base.z);
    n.material.rotation += d.rot * dt;
    n.material.opacity = 0.65 + 0.2 * Math.sin(t * 0.08 + d.phase);
  }
  planet.rotation.y += dt * 0.05 * k;
  planetDepth.rotation.copy(planet.rotation);
  // 两种看法之间：约 1.4 秒飞过去
  if (near.m !== near.target) {
    near.m = near.target > near.m ? Math.min(1, near.m + dt / (reduce ? 0.3 : 1.4)) : Math.max(0, near.m - dt / (reduce ? 0.3 : 1.4));
  }
  if (near.bands) {
    // 飞近途中浮现，后半程又淡出：等近景的图（带它自己的环）淡入时，3D 这边只剩星球，两套环不会叠在一起
    // 3D 的环：飞近途中浮现，随后和贴着星球长出来的近景图交替（一边淡出、一边淡入）
    const show = Math.min(1, Math.max(0, (near.m - 0.15) / 0.25)) * (1 - Math.min(1, Math.max(0, (near.m - 0.4) / 0.4)));
    for (const b of near.bands) {
      // 图例选了一类：只有那一道亮着；日历选了一天：光丝都暗下去，只剩那天的光点
      const want = focusConv != null ? 0.12 : !focusCat || focusCat === b.cat ? 1 : 0.1;
      b.fade += (want - b.fade) * (1 - Math.exp(-dt * 6));
      b.streaks.material.uniforms.opacity.value = show * b.fade;
      b.streaks.material.uniforms.res.value.set(innerWidth * renderer.getPixelRatio(), innerHeight * renderer.getPixelRatio());
      b.sparks.material.uniforms.opacity.value = show * b.fade;
      b.sparks.material.uniforms.scale.value = innerHeight * 0.5;
      b.sparks.material.uniforms.time.value = t;
      b.streaks.visible = b.sparks.visible = show > 0;
    }
  }
  if (near.glow) {
    near.glow.material.uniforms.opacity.value = 0; // 过渡里只留一套环：近景的环从星球身上长出来，3D 的近景光丝、光点不再出现
    near.glow.visible = near.m > 0;
    near.glow.material.uniforms.scale.value = renderer.getPixelRatio();
  }
  if (dust) { dust.material.opacity = (daylight ? 0.85 : 0.32) * Math.max(0, 1 - near.m / 0.75); dust.visible = near.m < 0.75; }
  if (rocks) rocks.visible = near.m < 0.75;
  // 近景：环面里自己慢慢转，手指拖着转、松手带惯性
  if (!pointer.down && Math.abs(near.vel) > 0.005) { near.spinT += near.vel * dt; near.vel *= Math.exp(-dt * 3.2); }
  if (!pointer.down && near.m > 0.5) near.spinT += dt * FLOW.drift * k; // 没人碰时的自转（见 saturn-art.js 的 FLOW）
  near.spin += (near.spinT - near.spin) * (1 - Math.exp(-dt * 3)); // 跟手但不发飘
  spinGroup.rotation.y = near.spin;
  updateRocks(t * k, dt * k);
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
  const artXf = planetToArt();
  planetArt.artBlend.value = THREE.MathUtils.smoothstep(near.m, .45, .95);
  planetArt.artDaylight.value = daylight ? 1 : 0;
  planetArt.artXf.value.set(artXf.s, artXf.tx, artXf.ty);
  planetArt.artScreen.value.set(innerWidth, innerHeight, renderer.getPixelRatio());
  artFade = Math.min(1, Math.max(0, (near.m - 0.35) / 0.55)); // 近景图贴着星球、从半路慢慢淡入 // 3D 的环淡出以后、星球快和图重合时淡入
  planetArt.artRing.value = artFade;
  // One globe, one orientation and one rotation clock in both views. Only the
  // ring layer is composited on top, so no second planet can cross-fade through.
  if (skyMat.opacity > 0) { // 先铺天，再在上面画场景
    renderer.autoClear = false; renderer.clear();
    renderer.render(skyScene, skyCam); renderer.render(scene, camera);
    renderer.autoClear = true;
  } else renderer.render(scene, camera);
  if (artFade > 0) {
    const focus = focusConv != null ? 99 : focusCat ? CAT_INDEX[focusCat] ?? -1 : -1;
    art.render({ time: t, spin: near.spin, fade: artFade, focus, light: daylight, sky: daySkyRaw, xf: artXf });
  }
  if (running) frameId = requestAnimationFrame(frame);
}
function start() {
  if (running) return;
  running = true;
  last = performance.now();
  frameId = requestAnimationFrame(frame);
}
function stop() {
  running = false;
  cancelAnimationFrame(frameId);
}

// App 里：父页面告诉我什么时候露出来、什么时候藏起来，以及状态栏的高度
addEventListener("message", (e) => {
  if (e.origin !== location.origin || !e.data) return;
  if (e.source === constellationFrame?.contentWindow) {
    if (inConstellation() && e.data.type === "constellation:back") changeView(planetMode);
    return;
  }
  if (e.source !== parent) return;
  if (e.data.type === "saturn:show") {
    for (const k of ["sat", "sab"]) if (e.data[k]) document.documentElement.style.setProperty(`--${k}`, e.data[k]);
    saturnVisible = true;
    if (e.data.near) setView("near", false);
    if (inConstellation()) return showConstellation();
    view.dist = baseDist() + 1.2; // 每次进来都从稍远处推近一点
    start();
    // 拉最新的 GAP 等滑进来以后再做：滑动途中解析数据、重建石头会顿一下
    clearTimeout(loadTimer);
    loadTimer = setTimeout(() => load().catch((err) => console.warn(err)), 450);
  } else if (e.data.type === "saturn:hide") {
    saturnVisible = false;
    stop();
    syncConstellation();
    toggleViewMenu(false);
    clearTimeout(loadTimer);
    closeCard();
    closeCal();
  } else if (e.data.type === "saturn:filter") {
    hostFilter(e.data);
  } else if (e.data.type === "saturn:back") {
    if ($("#view-menu").classList.contains("open")) return toggleViewMenu(false);
    if (inConstellation()) return changeView(planetMode);
    if (closeCal()) return;
    if ($("#card").classList.contains("open")) return closeCard();
    goHome();
  }
});

let savedView = "full";
try {
  if (localStorage.getItem("saturnPlanetView") === "near") planetMode = "near";
  const saved = localStorage.getItem("saturnView");
  if (["near", "constellation"].includes(saved)) savedView = saved;
} catch {}
if (hosted) { planetMode = "near"; savedView = "near"; } // App 里只留近景：全景、星图不再提供
setView(savedView, false);

if (!embedded) {
  load().catch((e) => console.warn(e));
} else {
  placeCamera();
  renderer.render(scene, camera);
  tell({ type: "saturn:ready" });
  // 在后台先装好时就把石头排好，第一次划进来就是满的
  setTimeout(() => {
    if (!inConstellation()) load().then(() => !running && !inConstellation() && renderer.render(scene, camera)).catch(console.warn);
  }, 800);
}
