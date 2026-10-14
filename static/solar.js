// MindGap 星系原型：Iris 是太阳，功能是行星；土星（GAP 库）的环由你的 GAP 组成，一个 GAP 一块石头。
// 首页 → 往上滑镜头拉远看见整个星系 → 点行星飞过去；土星环里点石头看那条 GAP。
import * as THREE from "/static/vendor/three.module.min.js";

const $ = (s) => document.querySelector(s);
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
const CATEGORIES = [ // 土星环从内到外：每个类别一道环带
  ["单词", "#ffb27a"], ["表达", "#ff8a6a"], ["语法", "#ec6f93"], ["发音", "#c98bd8"], ["听力", "#8fb7e8"], ["语用", "#9fd3b8"],
];
const CAT_INDEX = Object.fromEntries(CATEGORIES.map(([c], i) => [c, i]));

// ---------- 场景 ----------
const canvas = $("#scene");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(50, 1, 0.05, 500);
function resize() {
  renderer.setSize(innerWidth, innerHeight, false);
  camera.aspect = innerWidth / innerHeight;
  camera.updateProjectionMatrix();
}
addEventListener("resize", resize);
resize();

scene.add(new THREE.AmbientLight(0xffe8dc, 0.28));
const sunLight = new THREE.PointLight(0xffd2b0, 60, 0, 1.6);
scene.add(sunLight);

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
  [4, "120, 150, 230", -60, -30, -60, 110], [5, "255, 190, 120", 30, 10, -40, 90]].forEach(([seed, rgb, x, y, z, size]) => {
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: cloudTexture(seed * 7 + 3, rgb), transparent: true, depthWrite: false,
    blending: THREE.AdditiveBlending, opacity: 0.9 }));
  sp.position.set(x, y, z);
  sp.scale.set(size, size * 0.7, 1);
  sp.userData = { base: sp.position.clone(), phase: seed * 1.7, rot: (seed % 2 ? 1 : -1) * 0.006 };
  scene.add(sp);
  nebulae.push(sp);
});

// 远处的星：很淡，慢慢转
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

function glowTexture(inner, outer) {
  const c = Object.assign(document.createElement("canvas"), { width: 256, height: 256 });
  const x = c.getContext("2d");
  const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
  g.addColorStop(0, inner); g.addColorStop(0.35, outer); g.addColorStop(1, "rgba(0,0,0,0)");
  x.fillStyle = g; x.fillRect(0, 0, 256, 256);
  return new THREE.CanvasTexture(c);
}

// ---------- 太阳：Iris ----------
const sun = new THREE.Group();
scene.add(sun);
// 恒星的表面：米粒组织不停翻滚，亮处白黄、暗处橙；边缘不是硬线，化进日冕里
const sunMat = new THREE.ShaderMaterial({
  uniforms: { t: { value: 0 } },
  transparent: true,
  vertexShader: `varying vec3 vP; varying vec3 vN; varying vec3 vV; void main(){ vP = position; vN = normalize(normalMatrix * normal);
    vec4 mv = modelViewMatrix * vec4(position, 1.0); vV = -mv.xyz; gl_Position = projectionMatrix * mv; }`,
  fragmentShader: `uniform float t; varying vec3 vP; varying vec3 vN; varying vec3 vV;

vec3 mod289(vec3 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 mod289(vec4 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 permute(vec4 x){return mod289(((x*34.0)+1.0)*x);}
vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
float snoise(vec3 v){
  const vec2 C=vec2(1.0/6.0,1.0/3.0); const vec4 D=vec4(0.0,0.5,1.0,2.0);
  vec3 i=floor(v+dot(v,C.yyy)); vec3 x0=v-i+dot(i,C.xxx);
  vec3 g=step(x0.yzx,x0.xyz); vec3 l=1.0-g; vec3 i1=min(g.xyz,l.zxy); vec3 i2=max(g.xyz,l.zxy);
  vec3 x1=x0-i1+C.xxx; vec3 x2=x0-i2+C.yyy; vec3 x3=x0-D.yyy;
  i=mod289(i);
  vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));
  float n_=0.142857142857; vec3 ns=n_*D.wyz-D.xzx;
  vec4 j=p-49.0*floor(p*ns.z*ns.z); vec4 x_=floor(j*ns.z); vec4 y_=floor(j-7.0*x_);
  vec4 x=x_*ns.x+ns.yyyy; vec4 y=y_*ns.x+ns.yyyy; vec4 h=1.0-abs(x)-abs(y);
  vec4 b0=vec4(x.xy,y.xy); vec4 b1=vec4(x.zw,y.zw);
  vec4 s0=floor(b0)*2.0+1.0; vec4 s1=floor(b1)*2.0+1.0; vec4 sh=-step(h,vec4(0.0));
  vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy; vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
  vec3 p0=vec3(a0.xy,h.x); vec3 p1=vec3(a0.zw,h.y); vec3 p2=vec3(a1.xy,h.z); vec3 p3=vec3(a1.zw,h.w);
  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
  p0*=norm.x; p1*=norm.y; p2*=norm.z; p3*=norm.w;
  vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0); m=m*m;
  return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
}

    void main(){
      vec3 q = vP * 1.6;
      float n1 = snoise(q * 1.2 + vec3(0.0, t * 0.35, t * 0.2));
      float n2 = snoise(q * 3.1 + vec3(n1 * 1.4, -t * 0.6, t * 0.45));
      float n3 = snoise(q * 7.5 + vec3(n2 * 1.8, t * 0.9, -t * 0.7));
      float f = 0.55 + 0.32 * n1 + 0.22 * n2 + 0.12 * n3;   // 大的涌动 + 米粒 + 细小的翻滚
      vec3 deep = vec3(0.95, 0.42, 0.08), mid = vec3(1.0, 0.72, 0.18), hot = vec3(1.0, 0.95, 0.72);
      vec3 col = mix(deep, mid, smoothstep(0.2, 0.6, f));
      col = mix(col, hot, smoothstep(0.62, 1.0, f));
      float facing = abs(dot(normalize(vN), normalize(vV)));
      float rim = 1.0 - smoothstep(0.0, 0.55, facing);
      col = mix(col, vec3(1.0, 0.84, 0.5), rim * 0.85);      // 边缘不是暗圈，而是化成光
      float alpha = smoothstep(0.0, 0.45, facing);
      gl_FragColor = vec4(col * alpha, alpha);
    }`,
});
sunMat.blending = THREE.CustomBlending; // 预乘：边缘只往上叠光，不把底下压暗
sunMat.blendSrc = THREE.OneFactor; sunMat.blendDst = THREE.OneMinusSrcAlphaFactor;
sun.add(new THREE.Mesh(new THREE.SphereGeometry(1.4, 64, 64), sunMat));
const sunGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture("rgba(255,214,120,.6)", "rgba(255,150,40,.16)"),
  blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
sunGlow.scale.set(7, 7, 1);
sunGlow.material.depthTest = false; // 辉光先画、不被太阳挡住：太阳化开的边缘透出来的是光，不是黑底
sunGlow.renderOrder = -1;
sun.add(sunGlow);
// 日冕：外面一圈会起伏的光
const corona = new THREE.Mesh(new THREE.PlaneGeometry(6.4, 6.4), new THREE.ShaderMaterial({
  uniforms: { t: { value: 0 } }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  vertexShader: `varying vec2 vU; void main(){ vU = uv * 2.0 - 1.0; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
  fragmentShader: `uniform float t; varying vec2 vU;

vec3 mod289(vec3 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 mod289(vec4 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 permute(vec4 x){return mod289(((x*34.0)+1.0)*x);}
vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
float snoise(vec3 v){
  const vec2 C=vec2(1.0/6.0,1.0/3.0); const vec4 D=vec4(0.0,0.5,1.0,2.0);
  vec3 i=floor(v+dot(v,C.yyy)); vec3 x0=v-i+dot(i,C.xxx);
  vec3 g=step(x0.yzx,x0.xyz); vec3 l=1.0-g; vec3 i1=min(g.xyz,l.zxy); vec3 i2=max(g.xyz,l.zxy);
  vec3 x1=x0-i1+C.xxx; vec3 x2=x0-i2+C.yyy; vec3 x3=x0-D.yyy;
  i=mod289(i);
  vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));
  float n_=0.142857142857; vec3 ns=n_*D.wyz-D.xzx;
  vec4 j=p-49.0*floor(p*ns.z*ns.z); vec4 x_=floor(j*ns.z); vec4 y_=floor(j-7.0*x_);
  vec4 x=x_*ns.x+ns.yyyy; vec4 y=y_*ns.x+ns.yyyy; vec4 h=1.0-abs(x)-abs(y);
  vec4 b0=vec4(x.xy,y.xy); vec4 b1=vec4(x.zw,y.zw);
  vec4 s0=floor(b0)*2.0+1.0; vec4 s1=floor(b1)*2.0+1.0; vec4 sh=-step(h,vec4(0.0));
  vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy; vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
  vec3 p0=vec3(a0.xy,h.x); vec3 p1=vec3(a0.zw,h.y); vec3 p2=vec3(a1.xy,h.z); vec3 p3=vec3(a1.zw,h.w);
  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
  p0*=norm.x; p1*=norm.y; p2*=norm.z; p3*=norm.w;
  vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0); m=m*m;
  return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
}

    void main(){
      float r = length(vU); float a = atan(vU.y, vU.x);
      float n = snoise(vec3(cos(a) * 1.6, sin(a) * 1.6, t * 0.25)) * 0.5 + snoise(vec3(cos(a) * 4.0, sin(a) * 4.0, t * 0.5)) * 0.25;
      float edge = 0.44 + 0.06 * n;
      float glow = smoothstep(edge + 0.42, edge, r) * smoothstep(0.3, 0.42, r);
      gl_FragColor = vec4(vec3(1.0, 0.78, 0.35) * glow * 0.55, glow * 0.55);
    }`,
}));
corona.material.depthTest = false; // 日冕也在太阳之前画：边缘化进光里，不留暗圈
corona.renderOrder = -1;
sun.add(corona);
// 笑眼：和 logo 同一双眼睛，总是朝着镜头
{
  const c = Object.assign(document.createElement("canvas"), { width: 256, height: 256 });
  const x = c.getContext("2d");
  x.translate(128 - 60 * 1.6, 128 - 61 * 1.6); x.scale(1.6, 1.6);
  x.strokeStyle = "rgba(110, 50, 10, 0.85)"; x.lineWidth = 11; x.lineCap = "round"; x.lineJoin = "round"; // 黄色上用深琥珀
  x.beginPath();
  for (const [f, a, i] of [[[16, 78], [36, 44], [52, 72]], [[104, 78], [84, 44], [68, 72]]]) {
    const p1 = [a[0] + (f[0] - a[0]) * 0.16, a[1] + (f[1] - a[1]) * 0.16], p2 = [a[0] + (i[0] - a[0]) * 0.224, a[1] + (i[1] - a[1]) * 0.224];
    x.moveTo(...f); x.lineTo(...p1); x.quadraticCurveTo(...a, ...p2); x.lineTo(...i);
  }
  x.stroke();
  const eyes = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthTest: false }));
  eyes.scale.set(1.9, 1.9, 1);
  eyes.renderOrder = 2;
  sun.add(eyes);
}

// ---------- 行星：功能 ----------
const system = new THREE.Group(); // 轨道平面稍微倾斜，从斜上方看
system.rotation.x = 0.32;
scene.add(system);

function orbitLine(r) {
  const pts = [];
  for (let i = 0; i <= 128; i++) pts.push(new THREE.Vector3(Math.cos(i / 128 * Math.PI * 2) * r, 0, Math.sin(i / 128 * Math.PI * 2) * r));
  const line = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color: 0xf3ece6, transparent: true, opacity: 0.09 }));
  system.add(line);
  return line;
}

function stripeTexture(colors) { // 木星的条纹
  const c = Object.assign(document.createElement("canvas"), { width: 64, height: 256 });
  const x = c.getContext("2d");
  let y = 0;
  while (y < 256) {
    const h = 8 + Math.random() * 22;
    x.fillStyle = colors[Math.floor(Math.random() * colors.length)];
    x.fillRect(0, y, 64, h);
    y += h;
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

const planets = [];
function planet(key, name, orbit, size, speed, phase, mesh) {
  const pivot = new THREE.Group();
  const holder = new THREE.Group();
  holder.position.x = orbit;
  holder.add(mesh);
  pivot.add(holder);
  pivot.rotation.y = phase;
  system.add(pivot);
  const hit = new THREE.Mesh(new THREE.SphereGeometry(size * 2.2, 12, 12), new THREE.MeshBasicMaterial({ visible: false }));
  holder.add(hit);
  const label = document.createElement("div");
  label.className = "label";
  label.innerHTML = `${name}<small></small>`;
  $("#labels").append(label);
  const p = { key, name, orbit, size, speed, pivot, holder, mesh, hit, label, line: orbitLine(orbit) };
  hit.userData.planet = p;
  planets.push(p);
  return p;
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
const std = (color, opts = {}) => softEdge(new THREE.MeshStandardMaterial({ color, roughness: 0.85, metalness: 0, ...opts }));
function haze(holder, size, rgb) { // 大气辉光
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(`rgba(${rgb}, .35)`, `rgba(${rgb}, .08)`),
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
  sp.scale.set(size * 3.4, size * 3.4, 1);
  sp.material.depthTest = false; // 同上：先画辉光，星球化开的边缘融进光里
  sp.renderOrder = -1;
  holder.add(sp);
}

// 设置：一个小小的空间站
const station = new THREE.Group();
station.add(new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.22, 0.22), std(0xd9d2cf, { metalness: 0.4, roughness: 0.4 })));
for (const s of [-1, 1]) {
  const panel = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.02, 0.18), std(0x7aa6d6, { metalness: 0.5, roughness: 0.3 }));
  panel.position.x = s * 0.34;
  station.add(panel);
}
planet("settings", "设置", 2.9, 0.22, 0.32, 0.6, station);

// 库状态：地球 + 月亮（自转一圈是一天，月亮圆缺是月份）
const earth = new THREE.Group();
earth.add(new THREE.Mesh(new THREE.SphereGeometry(0.4, 32, 32), std(0x3f8fa6, { roughness: 0.6 })));
const moon = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 16), std(0xd8d0c8));
moon.position.x = 0.75;
const moonPivot = new THREE.Group();
moonPivot.add(moon);
earth.add(moonPivot);
haze(planet("library", "库状态", 4.4, 0.4, 0.2, 2.4, earth).holder, 0.4, "120, 190, 215");

// GAP 库：土星（环在下面单独做，由 GAP 组成）
const saturnBody = new THREE.Group();
saturnBody.add(new THREE.Mesh(new THREE.SphereGeometry(0.62, 48, 48),
  softEdge(new THREE.MeshStandardMaterial({ map: stripeTexture(["#f2c99a", "#eab98a", "#f6d8b4", "#e2a77c"]), roughness: 0.9 }))));
const saturn = planet("gaps", "GAP 库", 6.7, 0.62, 0.11, 4.2, saturnBody);
haze(saturn.holder, 0.62, "242, 201, 154");

// 资料：木星，每份资料一颗卫星
const jupiterBody = new THREE.Group();
jupiterBody.add(new THREE.Mesh(new THREE.SphereGeometry(0.85, 48, 48),
  softEdge(new THREE.MeshStandardMaterial({ map: stripeTexture(["#c98a66", "#e3b089", "#a8664f", "#f0cfaa", "#b97a5c"]), roughness: 0.9 }))));
const jupiterMoons = new THREE.Group();
jupiterBody.add(jupiterMoons);
const jupiter = planet("materials", "资料", 9.6, 0.85, 0.07, 1.1, jupiterBody);
haze(jupiter.holder, 0.85, "227, 176, 137");

// 历史：彗星，彗尾是一天天的时间线
const cometBody = new THREE.Group();
cometBody.add(new THREE.Mesh(new THREE.SphereGeometry(0.16, 16, 16), new THREE.MeshBasicMaterial({ color: 0xe8f4ff })));
const cometGlow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture("rgba(220,240,255,.9)", "rgba(140,190,255,.25)"),
  blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
cometGlow.scale.set(1.2, 1.2, 1);
cometBody.add(cometGlow);
const tail = (() => {
  const n = 260, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const d = Math.pow(Math.random(), 0.7) * 2.6;
    pos.set([d, (Math.random() - 0.5) * d * 0.22, (Math.random() - 0.5) * d * 0.22], i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  return new THREE.Points(g, new THREE.PointsMaterial({ color: 0xbfdcff, size: 0.05, transparent: true, opacity: 0.6,
    blending: THREE.AdditiveBlending, depthWrite: false }));
})();
cometBody.add(tail);
const comet = planet("history", "历史", 12.4, 0.16, 0.05, 5.4, cometBody);

// ---------- 土星环：一个 GAP 一块石头 ----------
const ringGroup = new THREE.Group();
ringGroup.rotation.x = 0.42; // 环相对土星倾斜；挂在不自转的那一层，不跟着星球转
saturn.holder.add(ringGroup);
let rocks = null, rockData = [];
const RING_IN = 0.8, BAND = 0.11, DUST = RING_IN + BAND * 6 + 0.08;

function rockTexture() { return null; }

function buildRing(gaps) {
  if (rocks) { ringGroup.remove(rocks); rocks.geometry.dispose(); }
  const now = Date.now();
  rockData = gaps.map((g) => {
    const solved = g.status === "solved";
    const band = CAT_INDEX[g.category] ?? 1;
    const ang = Math.random() * Math.PI * 2;
    const rad = solved ? DUST + Math.random() * 0.18 : RING_IN + band * BAND + Math.random() * BAND * 0.9;
    const due = g.status === "active" && (!g.due_at || new Date(g.due_at).getTime() <= now);
    const fresh = now - new Date(g.created_at).getTime() < 3 * 86400 * 1000;
    const seen = Math.min(6, g.encounters?.length || 1);
    const stab = g.stability ? Math.min(1, Math.log2(1 + g.stability) / 6) : 0.3;
    return { g, ang, rad, y: (Math.random() - 0.5) * 0.025, size: (solved ? 0.01 : 0.016) + seen * 0.004,
      spin: Math.random() * 2 - 1, due, fresh, solved, stab, color: solved ? "#8c8590" : CATEGORIES[band][1],
      enter: fresh ? 1 : 0 }; // 新来的从外面缓缓飞进环里
  });
  const geo = new THREE.IcosahedronGeometry(1, 0);
  const mat = new THREE.MeshStandardMaterial({ roughness: 0.75, metalness: 0.05, flatShading: true });
  rocks = new THREE.InstancedMesh(geo, mat, Math.max(1, rockData.length));
  rocks.count = rockData.length;
  const c = new THREE.Color();
  rockData.forEach((r, i) => {
    c.set(r.color).multiplyScalar(0.55 + 0.45 * r.stab); // 记得越牢越亮
    rocks.setColorAt(i, c);
  });
  ringGroup.add(rocks);
  // 环上的细尘，让它远看也像一道环
  const n = 2600, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const a = Math.random() * Math.PI * 2, r = RING_IN + Math.random() * BAND * 6;
    pos.set([Math.cos(a) * r, (Math.random() - 0.5) * 0.02, Math.sin(a) * r], i * 3);
  }
  const dust = new THREE.BufferGeometry();
  dust.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  ringGroup.add(new THREE.Points(dust, new THREE.PointsMaterial({ color: 0xf2d6bd, size: 0.008, transparent: true, opacity: 0.5 })));
}

const dummy = new THREE.Object3D();
function updateRocks(t, dt) {
  if (!rocks) return;
  const pulse = 0.5 + 0.5 * Math.sin(t * 4);
  rockData.forEach((r, i) => {
    r.ang += dt * (0.03 / Math.sqrt(r.rad)); // 内圈转得快；整体很慢，显得稳
    if (r.enter > 0) r.enter = Math.max(0, r.enter - dt / 3.5);
    const rad = r.rad + r.enter * 1.6;
    dummy.position.set(Math.cos(r.ang) * rad, r.y + r.enter * 0.6, Math.sin(r.ang) * rad);
    dummy.rotation.set(t * r.spin, t * r.spin * 0.7, 0);
    const s = r.size * (r.due ? 1 + 0.35 * pulse : 1); // 今天到期的在一胀一缩地发光
    dummy.scale.set(s, s * 0.8, s * 0.9);
    dummy.updateMatrix();
    rocks.setMatrixAt(i, dummy.matrix);
  });
  rocks.instanceMatrix.needsUpdate = true;
  rocks.material.emissive = new THREE.Color(0xff9f6a).multiplyScalar(0.25 * pulse);
}

// ---------- 镜头：首页 / 星系 / 飞到某颗行星 ----------
// 镜头角度分“目标值”和“当前值”：手指只改目标，当前值每帧平滑地追过去（滤掉抖动）；松手后带一点惯性
const view = { mode: "home", focus: null, tween: null, yaw: 0, yawT: 0, sysYaw: 0, sysYawT: 0, sysPitch: 0.62, sysPitchT: 0.62,
  velX: 0, velY: 0 };
const camPos = new THREE.Vector3(0, 0.5, 8), camTarget = new THREE.Vector3();
camera.position.copy(camPos);
const HOME = { pos: new THREE.Vector3(0, 0.5, 8), target: new THREE.Vector3(0, 0, 0) };
// 星系：镜头绕着太阳，可以左右转、上下调俯仰
const SYSTEM = () => {
  const dist = 21 + (innerHeight / innerWidth) * 6;
  const pitch = view.sysPitch;
  return { pos: new THREE.Vector3(Math.sin(view.sysYaw) * Math.cos(pitch) * dist, Math.sin(pitch) * dist,
    Math.cos(view.sysYaw) * Math.cos(pitch) * dist), target: new THREE.Vector3(0, -1.2, 0) };
};

function focusView(p) {
  const w = new THREE.Vector3();
  p.holder.getWorldPosition(w);
  const dist = p.key === "gaps" ? 5.4 : p.size * 5 + 1.2;
  const toSun = w.clone().negate().setY(0).normalize();
  const base = Math.atan2(toSun.x, toSun.z) + 0.5;
  let dir = new THREE.Vector3(Math.sin(base + view.yaw), 0.42, Math.cos(base + view.yaw)).normalize();
  if (p.key === "gaps") { // 从环面的斜上方往下看，整道环都看得见
    const normal = new THREE.Vector3(0, 1, 0).applyQuaternion(ringGroup.getWorldQuaternion(new THREE.Quaternion()));
    dir = normal.multiplyScalar(1.1).add(dir.setY(0).normalize().multiplyScalar(0.8)).normalize();
  }
  return { pos: w.clone().add(dir.multiplyScalar(dist)), target: w };
}

function flyTo(dest, ms = 1600) {
  view.tween = { fromPos: camera.position.clone(), fromTarget: camTarget.clone(), dest, start: performance.now(), ms: reduce ? 1 : ms };
}

function setMode(mode, p = null) {
  view.mode = mode;
  view.focus = p;
  view.velX = view.velY = 0;
  $("#hint").style.opacity = mode === "home" ? 1 : 0;
  $("#legend").hidden = mode !== "focus" || p?.key !== "gaps";
  $("#title").textContent = mode === "focus" ? `${p.name}${p.key === "gaps" ? ` · ${rockData.length} 个 GAP` : ""}` : mode === "system" ? "星系" : "";
  closeCard();
  if (mode === "home") flyTo(HOME);
  else if (mode === "system") flyTo(SYSTEM());
  else flyTo(focusView(p));
  if (mode === "focus" && p.key !== "gaps") openPlaceholder(p);
}

// 往里一层：记进历史；往外一层：用历史退回（和手机的返回手势是同一件事）
function goIn(mode, p = null) {
  history.pushState({ mode, key: p?.key ?? null }, "");
  setMode(mode, p);
}
function goOut() {
  if (history.state && history.state.mode !== "home") history.back();
  else setMode(view.mode === "focus" ? "system" : "home");
}
addEventListener("popstate", (e) => {
  const st = e.state || { mode: "home" };
  setMode(st.mode, planets.find((p) => p.key === st.key) || null);
});
history.replaceState({ mode: "home", key: null }, "");

// 右上角的小眼睛：隐藏所有文字，只剩星系（记住选择）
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

// ---------- 手势：上滑看星系、下滑回去；点行星飞过去；在土星环里拖动转、点石头 ----------
const pointer = { down: false, x: 0, y: 0, moved: false };
canvas.addEventListener("pointerdown", (e) => {
  canvas.setPointerCapture?.(e.pointerId); // 手指滑出画布也照样收到
  Object.assign(pointer, { down: true, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, moved: false, t: performance.now() });
  view.velX = view.velY = 0;
});
canvas.addEventListener("pointermove", (e) => {
  if (!pointer.down) return;
  const dx = e.clientX - pointer.x, dy = e.clientY - pointer.y;
  if (Math.hypot(e.clientX - pointer.sx, e.clientY - pointer.sy) > 8) pointer.moved = true;
  if (pointer.moved && !view.tween) {
    const now = performance.now(), dtp = Math.max(8, now - pointer.t) / 1000;
    if (view.mode === "focus") view.yawT -= dx * 0.006;
    if (view.mode === "system") { // 拖着转整个星系
      view.sysYawT -= dx * 0.005;
      view.sysPitchT = Math.min(1.35, Math.max(0.15, view.sysPitchT + dy * 0.003));
    }
    // 记下手指的速度，松手后接着滑一小段
    view.velX = view.velX * 0.6 + (dx / dtp) * 0.4;
    view.velY = view.velY * 0.6 + (dy / dtp) * 0.4;
    pointer.t = now;
  }
  pointer.x = e.clientX; pointer.y = e.clientY;
});
function endPointer(e, cancelled) {
  if (!pointer.down) return;
  pointer.down = false;
  const dy = e.clientY - pointer.sy;
  if (view.mode === "home" && dy < -40) return goIn("system");
  if (!pointer.moved && !cancelled) tap(e.clientX, e.clientY);
}
canvas.addEventListener("pointerup", (e) => endPointer(e, false));
canvas.addEventListener("pointercancel", (e) => endPointer(e, true));

const ray = new THREE.Raycaster();
function tap(x, y) {
  ray.setFromCamera(new THREE.Vector2((x / innerWidth) * 2 - 1, -(y / innerHeight) * 2 + 1), camera);
  if (view.mode === "home") return goIn("system");
  if (view.mode === "system") {
    const hit = ray.intersectObjects(planets.map((p) => p.hit))[0];
    if (hit) goIn("focus", hit.object.userData.planet);
    else if (ray.intersectObject(sun.children[0])[0]) goOut();
    return;
  }
  if (view.focus?.key !== "gaps") return goOut();
  if (view.focus?.key === "gaps" && rocks) { // 石头很小：投影到屏幕上，点到 32px 以内最近的那块就算
    const m = new THREE.Matrix4(), v = new THREE.Vector3();
    let best = null, bestD = 32;
    for (let i = 0; i < rockData.length; i++) {
      rocks.getMatrixAt(i, m);
      v.setFromMatrixPosition(m).applyMatrix4(rocks.matrixWorld).project(camera);
      if (v.z > 1) continue;
      const d = Math.hypot((v.x + 1) / 2 * innerWidth - x, (1 - v.y) / 2 * innerHeight - y);
      if (d < bestD) { bestD = d; best = i; }
    }
    if (best != null) openGap(rockData[best]);
    else if ($("#card").classList.contains("open")) closeCard();
    else goOut(); // 没点中石头：退回星系
  }
}

function applyFocus() {
  const d = focusView(view.focus); // 用平滑后的 view.yaw
  camera.position.copy(d.pos);
  camTarget.copy(d.target);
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
    <div class="meta">${esc(next)} · 遇到 ${g.encounters?.length || 1} 次${g.stability ? ` · 记得住约 ${Math.max(1, Math.round(g.stability))} 天` : ""}</div>`;
  $("#card").classList.add("open");
}

function openPlaceholder(p) {
  const text = {
    library: "地球自转一圈是一天，月亮的圆缺是月份。这里以后放库状态日历：哪天整理了几个 GAP。",
    materials: `每一颗卫星是一份资料，现在有 ${jupiterMoons.children.length} 份。`,
    history: "彗尾是一天天的时间线，越靠近彗核越近。这里以后放按天的历史对话。",
    settings: "人造的空间站：人设、画像、主题这些设置以后放在这里。",
  }[p.key];
  $("#card-body").innerHTML = `<div class="tag">原型 · 先占位</div><h2>${esc(p.name)}</h2><p>${esc(text)}</p>`;
  $("#card").classList.add("open");
}

// ---------- 数据 ----------
async function load() {
  const get = async (url) => {
    const r = await fetch(url);
    if (r.status === 401) { location.href = "/login"; throw new Error("login"); }
    return r.json();
  };
  const [gaps, mats] = await Promise.all([get("/api/gaps?status="), get("/api/materials").catch(() => [])]);
  buildRing(gaps.filter((g) => !g.unit.ignored));
  saturn.label.querySelector("small").textContent = `${gaps.length} 个`;
  const due = gaps.filter((g) => g.status === "active" && (!g.due_at || new Date(g.due_at) <= new Date())).length;
  if (due) saturn.label.querySelector("small").textContent += ` · ${due} 个到期`;
  (mats || []).slice(0, 12).forEach((m, i) => {
    const moonMesh = new THREE.Mesh(new THREE.SphereGeometry(0.07 + Math.random() * 0.04, 12, 12), std(0xe9dccf));
    moonMesh.userData = { r: 1.25 + i * 0.13, a: Math.random() * 6.28, s: 0.6 / (1 + i * 0.2) };
    jupiterMoons.add(moonMesh);
  });
  jupiter.label.querySelector("small").textContent = `${(mats || []).length} 份`;
  $("#legend").innerHTML = CATEGORIES.map(([c, col]) => `<span><i style="background:${col}"></i>${c}</span>`).join("")
    + `<span><i style="background:#8c8590"></i>已解决</span><span>发光：今天到期</span>`;
}

// ---------- 动画 ----------
let last = performance.now();
const tmp = new THREE.Vector3();
function frame(now) {
  const t = now / 1000, dt = Math.min(0.05, (now - last) / 1000);
  last = now;
  const k = reduce ? 0.2 : 1;
  sunMat.uniforms.t.value = t * k;
  sun.rotation.y += dt * 0.02 * k;
  corona.lookAt(camera.position);
  corona.material.uniforms.t.value = t * k;
  for (const n of nebulae) { // 星云很慢地漂移、呼吸
    const d = n.userData;
    n.position.set(d.base.x + Math.sin(t * 0.03 + d.phase) * 3, d.base.y + Math.cos(t * 0.025 + d.phase) * 2, d.base.z);
    n.material.rotation += d.rot * dt;
    n.material.opacity = 0.75 + 0.2 * Math.sin(t * 0.08 + d.phase);
  }
  for (const p of planets) {
    if (view.mode !== "focus") p.pivot.rotation.y += dt * p.speed * 0.4 * k; // 飞到某颗行星时，轨道先停住
    p.mesh.rotation.y += dt * 0.12 * k;
  }
  moonPivot.rotation.y += dt * 0.3 * k;
  station.rotation.z = Math.sin(t * 0.5) * 0.3;
  jupiterMoons.children.forEach((m) => {
    m.userData.a += dt * m.userData.s * 0.4 * k;
    m.position.set(Math.cos(m.userData.a) * m.userData.r, Math.sin(m.userData.a * 0.7) * 0.08, Math.sin(m.userData.a) * m.userData.r);
  });
  // 彗尾总是背着太阳
  comet.holder.getWorldPosition(tmp);
  cometBody.lookAt(tmp.clone().multiplyScalar(2));
  cometBody.rotateY(-Math.PI / 2);
  updateRocks(t * k, dt * k);

  // 首页时行星淡出、星系里淡入
  const show = view.mode === "home" ? 0 : 1;
  for (const p of planets) {
    p.holder.scale.setScalar(THREE.MathUtils.lerp(p.holder.scale.x, show || 0.001, Math.min(1, dt * 3)));
    p.line.material.opacity = THREE.MathUtils.lerp(p.line.material.opacity, show * 0.09, Math.min(1, dt * 3));
  }

  if (!pointer.down && (Math.abs(view.velX) > 1 || Math.abs(view.velY) > 1)) { // 惯性
    if (view.mode === "system") {
      view.sysYawT -= view.velX * dt * 0.005;
      view.sysPitchT = Math.min(1.35, Math.max(0.15, view.sysPitchT + view.velY * dt * 0.003));
    } else if (view.mode === "focus") view.yawT -= view.velX * dt * 0.006;
    const decay = Math.exp(-dt * 3.2);
    view.velX *= decay; view.velY *= decay;
  }
  const follow = 1 - Math.exp(-dt * (reduce ? 20 : 4.5)); // 平滑滤波：越小越稳越慢
  view.sysYaw += (view.sysYawT - view.sysYaw) * follow;
  view.sysPitch += (view.sysPitchT - view.sysPitch) * follow;
  view.yaw += (view.yawT - view.yaw) * follow;

  if (view.tween) {
    const { fromPos, fromTarget, dest, start, ms } = view.tween;
    let e = Math.min(1, (now - start) / ms);
    e = 0.5 - 0.5 * Math.cos(Math.PI * e); // 正弦缓动：起步和落地都很柔
    if (view.mode === "system") Object.assign(dest, SYSTEM());
    const d = view.mode === "focus" ? focusView(view.focus) : dest; // 行星在动：一路追着它
    camera.position.lerpVectors(fromPos, d.pos, e);
    camTarget.lerpVectors(fromTarget, d.target, e);
    if (e >= 1) view.tween = null;
  } else if (view.mode === "focus") {
    applyFocus();
  } else if (view.mode === "system") {
    const d = SYSTEM();
    camera.position.copy(d.pos);
    camTarget.copy(d.target);
  }
  camera.lookAt(camTarget);

  // 行星名字：跟着行星在屏幕上的位置
  for (const p of planets) {
    p.holder.getWorldPosition(tmp);
    const v = tmp.clone().project(camera);
    const visible = view.mode === "system" && v.z < 1;
    p.label.style.opacity = visible ? 1 : 0;
    if (visible) {
      p.label.style.left = `${(v.x + 1) / 2 * innerWidth}px`;
      p.label.style.top = `${(1 - v.y) / 2 * innerHeight + 18 + p.size * 14}px`;
    }
  }
  renderer.render(scene, camera);
  requestAnimationFrame(frame);
}

load().catch((e) => console.warn(e));
requestAnimationFrame(frame);
