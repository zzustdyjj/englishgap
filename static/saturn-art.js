// 近景的“画”：不摆真实的 3D 线，而是在屏幕上逐像素算出光（像壁纸那样）。
// 环是屏幕上的一族同心椭圆（照着土星壁纸量出来的：中心在左边缘、约半屏高，往右上倾斜约 41°，很扁），
// 每个像素先换算成“在环上的半径 u、沿环的角度 φ”，再查几张预先算好的纹理：
//   沿半径的亮度谱（细细的亮丝和暗缝）× 沿环方向拉长的噪声（细丝有断有续）＋ 柔光；
//   白色的尘埃闪点按 (u, φ) 网格撒，一部分会闪；
// 星球是一个有明暗、有云带的圆，环的前半圈挡在它前面，后半圈被它挡住。
// GAP 是彩色小点：按同一套 (u, φ) 换算到屏幕上画，所以落在自己类别那道带上、跟着环转，也能点。
import * as THREE from "/static/vendor/three.module.min.js";

// 照壁纸量的形状（单位：屏幕宽度；y 向下）
export const ART = {
  cx: 0.0, cy: 1.14,          // 环的中心
  theta: -0.724,              // 倾斜（弧度，往右上）
  k: 0.35, k1: 0.62,          // 扁度：短轴 / 长轴（内沿 → 外沿：越往外越圆，像透视里近处被放大）
  dc: 0.55,                   // 越往外，椭圆中心越往近处（屏幕下方）挪
  r0: 0.85, r1: 2.2,          // 环的内沿、外沿（长轴方向）
  edges: [0, 0.34, 0.5, 0.63, 0.76, 0.88, 1], // 六道带的分界：金色那道最宽（像壁纸）
  px: -0.14, py: 1.0, pr: 0.68, // 星球的中心和半径
};

function radialTexture() {
  // R：细亮丝（很多条细高斯叠起来，强弱不一）；G：柔光用的平滑包络；B：暗缝
  const n = 2048, data = new Uint8Array(n * 4);
  const lines = new Float32Array(n), env = new Float32Array(n);
  for (let i = 0; i < 900; i++) {
    const c = Math.random(), w = 0.0004 + Math.random() ** 2 * 0.0016, a = 0.25 + Math.random() ** 1.5 * 0.75;
    const lo = Math.max(0, Math.floor((c - w * 4) * n)), hi = Math.min(n - 1, Math.ceil((c + w * 4) * n));
    for (let j = lo; j <= hi; j++) lines[j] += a * Math.exp(-(((j / n - c) / w) ** 2));
  }
  // 包络：几道宽的亮带和几道暗缝，内侧亮、外侧慢慢变暗
  const bumps = Array.from({ length: 7 }, () => [Math.random(), 0.03 + Math.random() * 0.1, 0.4 + Math.random() * 0.6]);
  const gaps = Array.from({ length: 4 }, () => [0.1 + Math.random() * 0.8, 0.004 + Math.random() * 0.012]);
  for (let j = 0; j < n; j++) {
    const u = j / n;
    let e = 0.45 + 0.55 * Math.exp(-(((u - 0.18) / 0.35) ** 2));
    for (const [c, w, a] of bumps) e += 0.35 * a * Math.exp(-(((u - c) / w) ** 2));
    for (const [c, w] of gaps) e *= 1 - 0.85 * Math.exp(-(((u - c) / w) ** 2));
    env[j] = e * Math.min(1, u / 0.015) * Math.min(1, (1 - u) / 0.12);
  }
  const maxL = Math.max(...lines);
  for (let j = 0; j < n; j++) {
    data[j * 4] = Math.min(255, (lines[j] / maxL) * 255 * 1.4);
    data[j * 4 + 1] = Math.min(255, (env[j] / 1.6) * 255);
    data[j * 4 + 2] = 255;
    data[j * 4 + 3] = 255;
  }
  const t = new THREE.DataTexture(data, n, 1, THREE.RGBAFormat);
  t.magFilter = t.minFilter = THREE.LinearFilter;
  t.wrapS = THREE.ClampToEdgeWrapping;
  t.needsUpdate = true;
  return t;
}
function noiseTexture() {
  // 平滑的值噪声（会平铺），用来让细丝沿环的方向有断有续
  const n = 256, data = new Uint8Array(n * n * 4), g = 32, grid = new Float32Array((g + 1) * (g + 1));
  for (let i = 0; i < grid.length; i++) grid[i] = Math.random();
  for (let y = 0; y <= g; y++) grid[y * (g + 1) + g] = grid[y * (g + 1)];
  for (let x = 0; x <= g; x++) grid[g * (g + 1) + x] = grid[x];
  const sm = (t) => t * t * (3 - 2 * t);
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const fx = (x / n) * g, fy = (y / n) * g, ix = Math.floor(fx), iy = Math.floor(fy), tx = sm(fx - ix), ty = sm(fy - iy);
    const v = (a, b) => grid[(iy + b) * (g + 1) + ix + a];
    const val = (v(0, 0) * (1 - tx) + v(1, 0) * tx) * (1 - ty) + (v(0, 1) * (1 - tx) + v(1, 1) * tx) * ty;
    const o = (y * n + x) * 4;
    data[o] = data[o + 1] = data[o + 2] = val * 255;
    data[o + 3] = 255;
  }
  const t = new THREE.DataTexture(data, n, n, THREE.RGBAFormat);
  t.magFilter = t.minFilter = THREE.LinearFilter;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.needsUpdate = true;
  return t;
}

const FRAG = `
precision highp float;
uniform vec2 res; uniform float time, spin, fade, focus, light;
uniform vec2 C; uniform float theta, k, k1, dc, r0, r1; uniform vec3 P; uniform float edges[7];
uniform vec3 cols[6]; uniform sampler2D radial, noise;
varying vec2 vUv;
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
vec2 hash2(vec2 p) { return vec2(hash(p), hash(p + 17.3)); }
vec3 bandColor(float u) {
  vec3 c = vec3(0.0); float wsum = 0.0;
  for (int i = 0; i < 6; i++) {
    float lo = edges[i], hi = edges[i + 1];
    float w = smoothstep(lo - 0.05, lo + 0.05, u) - smoothstep(hi - 0.05, hi + 0.05, u);
    float f = focus < 0.0 || abs(focus - float(i)) < 0.5 ? 1.0 : 0.12;
    c += cols[i] * w * f; wsum += w;
  }
  return wsum > 0.0 ? c / max(wsum, 1e-3) * wsum : cols[0];
}
void main() {
  vec2 q = vec2(gl_FragCoord.x / res.x, (res.y - gl_FragCoord.y) / res.x); // 屏幕坐标（宽度为 1，y 向下）
  float cs = cos(-theta), sn = sin(-theta);
  vec2 d0 = q - C;
  vec2 dl0 = vec2(cs * d0.x - sn * d0.y, sn * d0.x + cs * d0.y);
  // 每一圈的扁度和中心都随半径变（外圈更圆、中心更靠近你）：这个像素落在哪一圈上，用二分法找
  float lo = -0.3, hi = 1.8;
  for (int it = 0; it < 14; it++) {
    float mid = 0.5 * (lo + hi);
    vec2 dm = dl0 - vec2(0.0, dc * mid);
    float g = length(vec2(dm.x, dm.y / mix(k, k1, mid))) - (r0 + mid * (r1 - r0));
    if (g > 0.0) lo = mid; else hi = mid;
  }
  float u = 0.5 * (lo + hi);
  float kk = mix(k, k1, u);
  vec2 dl = dl0 - vec2(0.0, dc * u);
  float phi = atan(dl.y / kk, dl.x);
  bool front = dl.y > 0.0; // 椭圆靠下的半圈离你近，挡在星球前面

  // 环：细亮丝 × 沿环方向的断续 ＋ 柔光
  vec3 ring = vec3(0.0); float ringCover = 0.0;
  if (u > -0.02 && u < 1.02) {
    vec4 rt = texture2D(radial, vec2(clamp(u, 0.0, 1.0), 0.5));
    float a = phi + spin;
    float n1 = texture2D(noise, vec2(u * 46.0, a * 0.55)).r;
    float n2 = texture2D(noise, vec2(u * 9.0 + 0.37, a * 0.2)).r;
    float streak = rt.r * smoothstep(0.25, 0.85, n1) * (0.55 + 0.9 * n2);
    float glow = rt.g;
    vec3 c = bandColor(u);
    float hot = (1.0 - smoothstep(0.05, 0.3, u)) * 0.45;
    ring = mix(c, vec3(1.0, 0.95, 0.82), hot * streak) * (streak * 2.3 * glow + glow * 0.38);
    ringCover = clamp(glow * 0.9 + streak * 0.6, 0.0, 0.92); // 挡在星球前面时遮住多少
  }
  // 白色尘埃闪点：按 (u, φ) 网格撒，大小、亮度各不相同，一部分会闪；环外也零星有一些
  vec3 dust = vec3(0.0);
  if (u > -0.12 && u < 1.25) {
    vec2 g = vec2(u * 260.0, (phi + spin) * 110.0);
    vec2 cell = floor(g), f = fract(g);
    float h = hash(cell);
    float density = u < 0.0 || u > 1.0 ? 0.93 : 0.62;
    if (h > density) {
      vec2 o = 0.3 + 0.4 * hash2(cell);
      vec2 cellPx = 1.0 / max(fwidth(g), vec2(1e-4)); // 一格在屏幕上有多少像素
      vec2 px = (f - o) * cellPx;
      // 点不能超出自己那一格（否则会被格子边切成“十”字）
      float r = min(0.6 + 2.6 * pow(hash(cell + 3.1), 3.0), 0.28 * min(cellPx.x, cellPx.y));
      float tw = 0.55 + 0.45 * sin(time * (0.7 + 2.0 * hash(cell + 7.7)) + 6.283 * hash(cell + 1.9));
      float s = 1.0 - smoothstep(r - 0.6, r + 0.6, length(px));
      float fo = focus < 0.0 ? 1.0 : 0.35;
      dust = vec3(1.0, 0.94, 0.84) * s * tw * fo * (0.55 + 0.45 * hash(cell + 5.0));
    }
  }
  // 星球：有明暗的圆，光从右上方来；云带很淡
  vec2 pn = (q - P.xy) / P.z;
  float pd = length(pn);
  float aaP = fwidth(pd) * 1.5;
  float inside = 1.0 - smoothstep(1.0 - aaP, 1.0, pd);
  vec3 planet = vec3(0.0);
  if (inside > 0.0) {
    vec3 nrm = vec3(pn.x, pn.y, sqrt(max(0.0, 1.0 - pd * pd)));
    float diff = max(0.0, dot(nrm, normalize(vec3(0.62, -0.5, 0.6))));
    float lat = sn * pn.x + cs * pn.y; // 云带沿环的方向
    float band = texture2D(noise, vec2(0.13, lat * 0.35)).r; // 很宽很淡的云带
    vec3 base = mix(vec3(0.55, 0.36, 0.17), vec3(0.98, 0.84, 0.58), pow(diff, 0.8));
    planet = base * (0.95 + 0.06 * band) * (0.1 + 0.95 * pow(diff, 1.3));
  }
  // 前半圈的环盖在星球上，后半圈被星球挡住
  float hide = front ? 0.0 : inside;
  // 整幅画不透明：近景有自己的深色夜空（两种主题都是，壁纸那种光只有在暗底上才出得来）
  vec3 sky = vec3(0.02, 0.016, 0.03);
  // 星球前面的那段环是实的：先遮住星球（光丝之间露出被压暗的星球），再叠上环自己的光
  float cover = front ? ringCover * inside : 0.0;
  vec3 col = sky * (1.0 - inside) + planet * inside * (1.0 - cover) + (ring + dust) * (1.0 - hide);
  gl_FragColor = vec4(col, fade);
}`;

export function createNearArt(renderer) {
  const scene = new THREE.Scene();
  const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const uniforms = {
    res: { value: new THREE.Vector2(1, 1) }, time: { value: 0 }, spin: { value: 0 }, fade: { value: 0 }, focus: { value: -1 },
    light: { value: 0 },
    C: { value: new THREE.Vector2(ART.cx, ART.cy) }, theta: { value: ART.theta }, k: { value: ART.k }, k1: { value: ART.k1 }, dc: { value: ART.dc },
    edges: { value: ART.edges },
    r0: { value: ART.r0 }, r1: { value: ART.r1 }, P: { value: new THREE.Vector3(ART.px, ART.py, ART.pr) },
    cols: { value: [] }, radial: { value: radialTexture() }, noise: { value: noiseTexture() },
  };
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms, vertexShader: "varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: FRAG, transparent: true, depthTest: false, depthWrite: false, extensions: { derivatives: true },
  }));
  scene.add(quad);
  // GAP 点：屏幕像素坐标（左上角是原点）
  const dotScene = new THREE.Scene();
  const dotCam = new THREE.OrthographicCamera(0, 1, 0, -1, -1, 1);
  let dots = null;
  const dotMat = new THREE.ShaderMaterial({
    uniforms: { ratio: { value: 1 }, fade: { value: 0 } },
    vertexShader: `attribute float psize; attribute vec3 pcolor; attribute float palpha; varying vec3 vColor; varying float vAlpha;
      uniform float ratio;
      void main() { vColor = pcolor; vAlpha = palpha; gl_PointSize = psize * ratio; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `uniform float fade; varying vec3 vColor; varying float vAlpha;
      void main() { float d = length(gl_PointCoord - 0.5) * 2.0; float aa = max(fwidth(d), 0.05);
        float c = 1.0 - smoothstep(1.0 - aa, 1.0, d); if (c <= 0.0) discard; gl_FragColor = vec4(vColor, c * vAlpha * fade); }`,
    transparent: true, depthTest: false, depthWrite: false, extensions: { derivatives: true },
  });
  // 屏幕上的位置（CSS 像素）；front：这一点在前半圈；hidden：在后半圈且被星球挡住
  function toScreen(u, phi, out = {}) {
    const W = innerWidth, rho = ART.r0 + u * (ART.r1 - ART.r0), kk = ART.k + (ART.k1 - ART.k) * u;
    const lx = Math.cos(phi) * rho, ly = Math.sin(phi) * rho * kk + ART.dc * u;
    const cs = Math.cos(ART.theta), sn = Math.sin(ART.theta);
    const x = ART.cx + cs * lx - sn * ly, y = ART.cy + sn * lx + cs * ly;
    out.x = x * W; out.y = y * W; out.front = ly > 0;
    out.hidden = !out.front && Math.hypot(x - ART.px, y - ART.py) < ART.pr;
    out.depth = Math.max(-1, Math.min(1, Math.sin(phi))); // -1 远 … 1 近
    out.front = Math.sin(phi) > 0;
    return out;
  }
  return {
    toScreen,
    setColors(hexes) { uniforms.cols.value = hexes.map((h) => new THREE.Color(h)); },
    setDots(n) {
      if (dots) { dotScene.remove(dots); dots.geometry.dispose(); }
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(Math.max(1, n) * 3), 3));
      g.setAttribute("pcolor", new THREE.BufferAttribute(new Float32Array(Math.max(1, n) * 3), 3));
      g.setAttribute("psize", new THREE.BufferAttribute(new Float32Array(Math.max(1, n)), 1));
      g.setAttribute("palpha", new THREE.BufferAttribute(new Float32Array(Math.max(1, n)), 1));
      g.setDrawRange(0, n);
      dots = new THREE.Points(g, dotMat);
      dots.frustumCulled = false;
      dotScene.add(dots);
      return dots.geometry.attributes;
    },
    render({ time, spin, fade, focus, light }) {
      const W = innerWidth, H = innerHeight, ratio = renderer.getPixelRatio();
      Object.assign(uniforms.res.value, { x: W * ratio, y: H * ratio });
      uniforms.time.value = time; uniforms.spin.value = spin; uniforms.fade.value = fade;
      uniforms.focus.value = focus; uniforms.light.value = light ? 1 : 0;
      uniforms.C.value.set(ART.cx, ART.cy); uniforms.theta.value = ART.theta; uniforms.k.value = ART.k;
      uniforms.k1.value = ART.k1; uniforms.dc.value = ART.dc; uniforms.edges.value = ART.edges;
      uniforms.r0.value = ART.r0; uniforms.r1.value = ART.r1; uniforms.P.value.set(ART.px, ART.py, ART.pr);
      dotCam.right = W; dotCam.bottom = -H; dotCam.updateProjectionMatrix();
      dotMat.uniforms.ratio.value = ratio; dotMat.uniforms.fade.value = fade;
      const auto = renderer.autoClear;
      renderer.autoClear = false;
      renderer.render(scene, cam);
      if (dots) renderer.render(dotScene, dotCam);
      renderer.autoClear = auto;
    },
  };
}
