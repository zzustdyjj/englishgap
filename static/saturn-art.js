// 近景：细线星环是离线画好的图（scripts/saturn_lab/render_lines.py），拆成三张；
// 星球始终由 saturn.js 的同一颗 3D 球绘制，这一层只合成星环与遮挡。
//   saturn-near-base.jpg   夜空、内圈连续的亮线，不含星球
//   saturn-near-flick.jpg  外圈会时隐时现的那部分线（全亮时的亮度 × 2）
//   saturn-near-data.png   每个像素：沿环的时间坐标 tau（R、G 16 位，近处疏、远处密：同样的流动，近处快、远处慢）、
//                          它属于哪根线（B，1–255；0 = 不闪）
// 手机上每帧只算“这根线此刻在这一段亮不亮”：明暗随着环转动沿 phi 流动——内圈连续的亮线看不出在转，外圈时隐时现的线
// 一流动就看得出（吸积盘边缘那种感觉）。公式和 render_lines.py 的 dash_at 一致，t=0 时就是离线预览的样子。
// 石头（尘埃、GAP）沿 saturn-ring-paths.bin 里每一圈的路移动：上半段在星球后面（被挡住），下半段挡在星球前面；
// 内圈快、外圈慢。形状是 saturn-rocks.png 里 16 种不规则碎石（make_rocks.py），尘埃暖金白、会闪，GAP 是类别色、不闪。
import * as THREE from "/static/vendor/three.module.min.js";

export const ART = { aspect: 2.1704, edges: [0, 0.2, 0.55, 0.66, 0.78, 0.9, 1.06] };
const V = "v=20261021-dbg2";
const PLANET = [-0.5088, 1.4279, 1.2143]; // 星球的圆（屏幕宽为单位，y 向下）
const PATH = { u0: -0.1, du: 0.025, nu: 65, nt: 512 }; // saturn-ring-paths.bin 的排布
// 近景流速（调试面板可改），默认按真实物理估的：
//   drift 没人碰时的自转快慢（用户定 0.025）
//   floor 远处（土星后面那段）的屏幕速度，前景为 1：镜头离近处的环约 0.9、离远处约 3.3，透视下约 1/4
//   pow、t0 从右肩往前景加速的陡度和起点：屏幕速度 ∝ 1/距离，从右肩（t≈0.47）起越近越快
//   dip 右肩（环的“耳朵”，ansa）减速：那里石头几乎正对着镜头跑，镜头只比环面高约 7°，横向分量只剩一小部分
//   kepler 内外圈差速：开普勒，角速度 ∝ r^-1.5（1 = 真实；0 = 整道环一起转）
//   dash 外圈闪烁段流速：约等于石头的速度（亮段是成团的物质，跟着一起走）
export const FLOW_DEFAULT = { drift: 0.025, floor: 0.25, pow: 1.5, t0: 0.45, dip: 0.6, kepler: 1, dash: 16 };
const FLOW = { ...FLOW_DEFAULT };
const SPIN_SCALE = 2.5; // 环转一弧度，画里走多远（让慢慢的自转也看得出）

const ART_ASPECT = ART.aspect.toFixed(4);
// 星球露出来的窗口和浅色边缘：环层和 saturn.js 里的星球着色器共用
export const EDGE_GLSL = `// The SAME 3D sphere remains underneath throughout the flight. Punch out its
// visible area; the foreground ring still masks its lower limb.
float sphereWindow(vec2 p) {
  float disc = 1.0 - smoothstep(1.2133, 1.2153, length(p - vec2(-0.5088, 1.4279)));
  float edge = mix(1.454,1.367,clamp((p.x+.1)/.1,0.0,1.0));
  edge = mix(edge,1.226,clamp(p.x/.15,0.0,1.0));
  edge = mix(edge,1.085,clamp((p.x-.15)/.15,0.0,1.0));
  edge = mix(edge,.933,clamp((p.x-.3)/.15,0.0,1.0));
  edge = mix(edge,.825,clamp((p.x-.45)/.1,0.0,1.0));
  edge = mix(edge,.781,clamp((p.x-.55)/.07,0.0,1.0));
  return disc * (1.0 - smoothstep(edge-.006,edge+.006,p.y));
}
// 浅色：图的边在浅色底上一眼就看得出。缩小时四边大范围化开（同深色）；左边镜像延伸、慢慢淡出；
// 右、上、下按“图边离屏幕边还有多远”化开——离得远化得宽，贴到屏幕边时正好收成 0。q：图坐标（图宽为单位）
float dayEdge(vec2 q, float s1, float W, float Hs, vec2 T) {
  vec2 uv = vec2(q.x, q.y / ${ART_ASPECT});
  float big = smoothstep(0.85, 0.45, s1);
  float ux = abs(uv.x);
  float edgeBig = smoothstep(0.0, 0.3, ux) * smoothstep(1.0, 0.6, ux) * smoothstep(0.0, 0.2, uv.y) * smoothstep(1.0, 0.75, uv.y);
  float a = mix(1.0, edgeBig, big) * (uv.x < 0.0 ? exp(uv.x / 0.08) : 1.0);
  if (s1 > .9999) return a;
  float gR = max(0.0, W - T.x - s1 * W) / W, gT = max(0.0, T.y) / W, gB = max(0.0, Hs - T.y - s1 * W * ${ART_ASPECT}) / W;
  float dR = (1.0 - ux) * s1, dT = uv.y * ${ART_ASPECT} * s1, dB = (1.0 - uv.y) * ${ART_ASPECT} * s1;
  return a * smoothstep(0.0, clamp(gR * 4.0, 1e-4, .35), dR) * smoothstep(0.0, clamp(gT * 4.0, 1e-4, .35), dT)
           * smoothstep(0.0, clamp(gB * 4.0, 1e-4, .35), dB);
}
`;

const RING_FRAG = `
precision highp float;
uniform sampler2D base, flick, data, matte, sky; uniform float lightMode; uniform vec2 res, xfT; uniform float aspect, fade, flow; uniform vec3 xf;
float fh(float x) { return fract(sin(x) * 43758.5453); }
${EDGE_GLSL}
void main() {
  float px = res.x / xf.z; // 每个 CSS 像素多少设备像素（xf.z 里存着屏幕 CSS 宽）
  vec2 cssP = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y) / px;
  vec2 q = (cssP - xfT) / (xf.x * xf.z);
  float coverage = 1.0 - sphereWindow(q);
  vec2 uv = vec2(q.x, q.y / aspect);
  // 图缩小跟着星球时（xf.x < 1），边上要处理，不能露出矩形的硬边；落定（xf.x = 1）以后都不起作用：
  //  · 缩得比较小：图内部四边大范围化开
  //  · 快铺满：左边（星球那侧）镜像延伸；右、上、下在图内侧一圈窄窄地淡到夜空色，图外那一窄条填夜空色
  float s1 = xf.x;
  float big = smoothstep(0.85, 0.45, s1);
  float edgeBig = smoothstep(0.0, 0.3, uv.x) * smoothstep(1.0, 0.6, uv.x) * smoothstep(0.0, 0.2, uv.y) * smoothstep(1.0, 0.75, uv.y);
  float fw = clamp((1.0 - s1) * 1.2, 0.0001, 0.3);
  float edgeSmall = smoothstep(1.0, 1.0 - fw, uv.x) * smoothstep(0.0, fw, uv.y) * smoothstep(1.0, 1.0 - fw * 0.5, uv.y);
  bool outR = uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0;
  float a = fade * mix(1.0, edgeBig, big);
  if (uv.x < 0.0) { a *= exp(uv.x / 0.08); uv.x = -uv.x; }   // 左边：镜像延伸，慢慢淡出
  vec3 skyc = lightMode > .5 ? texture2D(sky, gl_FragCoord.xy / res).rgb : vec3(0.03, 0.04, 0.05); // 浅色：和场景背景同一张天
  if (lightMode > .5) { // 浅色：边缘怎么化开见 dayEdge（星球那边用同一个函数决定被前环挡掉多少）
    a = fade * dayEdge(q, s1, xf.z, res.y / px, xfT);
    if (outR) discard;
    edgeSmall = 1.0;
  }
  if (outR) {
    float cover = smoothstep(0.75, 0.95, s1); // 快铺满时，图外那一窄条填夜空色（盖住后面的 3D）
    if (cover * fade < 0.002) discard;
    gl_FragColor = vec4(skyc, fade * cover * coverage);
    return;
  }
  if (a < 0.002) discard;
  vec2 st = vec2(uv.x, 1.0 - uv.y);
  if (q.x >= 0.0) coverage = 1.0-texture2D(matte,st).r;
  vec3 col = texture2D(base, st).rgb;
  vec4 d = texture2D(data, st);
  float lid = floor(d.b * 255.0 + 0.5);
  if (lid > 0.5) {
    float tau = (d.r * 255.0 * 256.0 + d.g * 255.0) / 65535.0;
    float freq = 5.0 + 9.0 * fh(lid * 12.9898), phase = fh(lid * 78.233) * 6.283, thr = 0.22 + 0.23 * fh(lid * 37.719);
    float pos = tau * freq * 16.0 + phase * 10.0 + flow; // flow 增大：明暗段往 tau 小的方向走（前下方 → 右肩 → 后上方，逆时针）
    float i = floor(pos), f = pos - i; f = f * f * (3.0 - 2.0 * f);
    float n0 = fh(lid * 3.17 + mod(i, 256.0) * 1.731), n1 = fh(lid * 3.17 + mod(i + 1.0, 256.0) * 1.731);
    float dash = smoothstep(thr - 0.12, thr + 0.12, mix(n0, n1, f));
    col += texture2D(flick, st).rgb * 0.5 * (0.25 + 0.75 * dash);
  }
  if (lightMode > .5) {
    // 浅色：扣掉图里烘焙的夜空，剩下的“光”画在黄昏天上——暗一些的线是带颜色的青铜、灰紫，最亮的线是香槟色，
    // 一明一暗交织，像日光下的丝。没有线的地方就是底下那张天（不压暗，过渡时图的边缘才看不出来）。不反相
    vec3 rawSky = vec3(.012,.019,.026) + clamp(1.0-q.y/1.3,0.0,1.0)*vec3(.018,.024,.030);
    vec3 nightSky = (1.0-exp(-rawSky*1.08))/(1.0-exp(-1.08));
    vec3 energy = max(col-nightSky*coverage,vec3(0.0));
    float strength = max(energy.r,max(energy.g,energy.b));
    vec3 hue = energy/max(strength,.001);
    vec3 deep = mix(vec3(.40,.34,.32), hue*.68, .5);          // 一般的线：带颜色的青铜、灰紫，比天暗一点
    vec3 lit = mix(hue, vec3(1.0,.97,.90), .62);               // 最亮的线：香槟色，比天亮
    vec3 ink = mix(deep, lit, smoothstep(.3, 1.1, strength));
    col = mix(skyc, ink, (1.0-exp(-strength*2.6))*.94);
  } else {
    col /= max(coverage,.001);
  }
  col = mix(skyc,col,s1 < .9999 ? edgeSmall : 1.0);
  gl_FragColor = vec4(col,a*coverage);
}`;

const ROCK_VERT = `
attribute float psize, palpha, sprite, angle; attribute vec3 pcolor;
uniform float ratio; varying vec3 vColor; varying float vAlpha, vSprite, vAngle;
void main() {
  vColor = pcolor; vAlpha = palpha; vSprite = sprite; vAngle = angle;
  gl_PointSize = psize * ratio;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;
const ROCK_FRAG = `
uniform sampler2D atlas; uniform float fade, lightMode;
varying vec3 vColor; varying float vAlpha, vSprite, vAngle;
void main() {
  // 点的中间一半是石头本身，外面是一圈柔和的光晕（壁纸里的碎石是发光的）
  vec2 q = gl_PointCoord - 0.5;
  float r = length(q) * 2.0;
  float halo = exp(-r * r * 9.0) * mix(0.55, 0.22, lightMode);
  float c = cos(vAngle), s = sin(vAngle);
  vec2 p = vec2(c * q.x - s * q.y, s * q.x + c * q.y) * 2.0 + 0.5;
  vec4 t = vec4(0.0);
  if (p.x > 0.0 && p.y > 0.0 && p.x < 1.0 && p.y < 1.0) {
    vec2 cell = vec2(mod(vSprite, 4.0), floor(vSprite / 4.0));
    t = texture2D(atlas, (cell + p) / 4.0);
  }
  float a = (t.a + halo * (1.0 - t.a)) * vAlpha * fade;
  if (a < 0.003) discard;
  vec3 rgb = vColor * (t.rgb * t.a * 1.6 + halo * (1.0 - t.a));
  gl_FragColor = lightMode > .5
    ? vec4(mix(vColor * (.55 + .75 * t.r), vColor, halo * (1.0 - t.a)), a)
    : vec4(rgb * vAlpha * fade, a);
}`;

export function createNearArt(renderer) {
  const loader = new THREE.TextureLoader();
  const tex = (name, nearest) => {
    const t = loader.load(`/static/${name}?${V}`);
    t.colorSpace = THREE.NoColorSpace;
    if (nearest) { t.magFilter = t.minFilter = THREE.NearestFilter; t.generateMipmaps = false; }
    else { t.minFilter = THREE.LinearMipmapLinearFilter; t.anisotropy = 4; }
    return t;
  };
  const ringU = {
    base: { value: tex("saturn-near-base.jpg") }, flick: { value: tex("saturn-near-flick.jpg") },
    matte: { value: tex("saturn-near-matte.png") },
    data: { value: tex("saturn-near-data.png", true) },
    lightMode: { value: 0 }, sky: { value: null },
    res: { value: new THREE.Vector2(1, 1) }, aspect: { value: ART.aspect }, fade: { value: 0 }, flow: { value: 0 },
    xf: { value: new THREE.Vector3(1, 0, 1) }, xfT: { value: new THREE.Vector2(0, 0) },
  };
  const ringScene = new THREE.Scene(), ringCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  ringScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms: ringU, vertexShader: "void main(){ gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: RING_FRAG, transparent: true, depthTest: false, depthWrite: false,
  })));

  // ---- 石头 ----
  let paths = null, tauTab = null, lineU = null;
  // 星点挂在细线上：远处（上方、土星后面）贴着线排成一列走；越往近处（中间到下方）离线越远，散中有序
  fetch(`/static/saturn-ring-lines.bin?${V}`).then((r) => r.arrayBuffer()).then((b) => {
    lineU = new Float32Array(b);
    for (const d of dust) {
      let lo = 0, hi = lineU.length - 1; // 离它原来位置最近的那根线
      while (hi - lo > 1) { const m = (lo + hi) >> 1; if (lineU[m] < d.u) lo = m; else hi = m; }
      d.u = Math.abs(lineU[lo] - d.u) < Math.abs(lineU[hi] - d.u) ? lineU[lo] : lineU[hi];
    }
  });
  const scatter = (t) => 0.014 * Math.min(1, Math.max(0, (t - 0.5) / 0.4)) ** 1.5; // 离线最多多远（环坐标）
  // 每一圈的“时间表”：沿路走过的屏幕距离 ÷ 这里的速度。按离镜头远近：屏幕上方那条远处的环（t 0.08–0.3）几乎在爬，
  // 只有前面的 0.07；绕过右肩才开始加速，越往左下越快。t < 0.08 是星球后面、屏幕外看不见的那段：让它走快些，
  // 不然石头都慢吞吞地堆在看不见的地方，前景反而稀了
  const vAt = (t) => Math.max(FLOW.floor + (1 - FLOW.floor) * Math.min(1, Math.max(0, (t - FLOW.t0) / (0.95 - FLOW.t0))) ** FLOW.pow,
    0.4 * (1 - t / 0.08)) * (1 - FLOW.dip * Math.exp(-(((t - 0.47) / 0.08) ** 2)));
  // 远近的大小：后面那段越靠后越小（最远约 0.35），右肩一带正常，前面那段越往左下越大
  const depthSize = (t) => t < 0.5 ? 0.35 + 0.65 * Math.min(1, Math.max(0, (t - 0.1) / 0.4)) ** 1.2 : 1 + 0.35 * Math.min(1, (t - 0.5) / 0.45);
  function buildTau() { // 流速参数改了（调试面板）就重算一遍：65 × 512，很快
    if (!paths) return;
    tauTab = tauTab || new Float32Array(PATH.nu * PATH.nt);
    for (let iu = 0; iu < PATH.nu; iu++) {
      let acc = 0;
      for (let it = 0; it < PATH.nt; it++) {
        if (it) {
          const o = (iu * PATH.nt + it) * 2;
          acc += Math.hypot(paths[o] - paths[o - 2], paths[o + 1] - paths[o - 1]) / vAt(it / (PATH.nt - 1));
        }
        tauTab[iu * PATH.nt + it] = acc;
      }
      for (let it = 0; it < PATH.nt; it++) tauTab[iu * PATH.nt + it] /= acc;
    }
  }
  fetch(`/static/saturn-ring-paths.bin?${V}`).then((r) => r.arrayBuffer()).then((b) => {
    paths = new Float32Array(b);
    buildTau();
  });
  // 第 iu 圈上，时间坐标 tau（0–1）在路上的参数 t：二分查表
  function tOfTau(iu, tau) {
    let lo = 0, hi = PATH.nt - 1;
    const base = iu * PATH.nt;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tauTab[base + m] < tau) lo = m; else hi = m; }
    const a = tauTab[base + lo], b = tauTab[base + hi];
    return (lo + (b > a ? (tau - a) / (b - a) : 0)) / (PATH.nt - 1);
  }
  // 第 u 圈、路上 t（0–1：前一半是星球后面那段，后一半是前面那段）处在屏幕上的位置（屏幕宽为单位）
  function pathAt(u, t, out) {
    const fu = Math.min(PATH.nu - 1.001, Math.max(0, (u - PATH.u0) / PATH.du));
    const iu = Math.floor(fu), au = fu - iu;
    const ft = t * (PATH.nt - 1), it = Math.min(PATH.nt - 2, Math.floor(ft)), at = ft - it;
    const g = (a, b, c) => paths[((a * PATH.nt) + b) * 2 + c];
    for (let c = 0; c < 2; c++) {
      const v0 = g(iu, it, c) * (1 - at) + g(iu, it + 1, c) * at;
      const v1 = g(iu + 1, it, c) * (1 - at) + g(iu + 1, it + 1, c) * at;
      out[c] = v0 * (1 - au) + v1 * au;
    }
    return out;
  }
  const rockScene = new THREE.Scene(), rockCam = new THREE.OrthographicCamera(0, 1, 0, -1, -1, 1);
  let rockGroupXf = { s: 1, tx: 0, ty: 0 };
  const atlas = tex("saturn-rocks.png");
  const rockMat = new THREE.ShaderMaterial({
    uniforms: { atlas: { value: atlas }, ratio: { value: 1 }, fade: { value: 0 }, lightMode: { value: 0 } },
    vertexShader: ROCK_VERT, fragmentShader: ROCK_FRAG,
    transparent: true, depthTest: false, depthWrite: false, blending: THREE.CustomBlending,
    blendSrc: THREE.OneFactor, blendDst: THREE.OneFactor, // 加亮
  });
  function cloud(n) {
    const g = new THREE.BufferGeometry();
    for (const [k, w] of [["position", 3], ["pcolor", 3], ["psize", 1], ["palpha", 1], ["sprite", 1], ["angle", 1]])
      g.setAttribute(k, new THREE.BufferAttribute(new Float32Array(Math.max(1, n) * w), w));
    g.setDrawRange(0, n);
    const p = new THREE.Points(g, rockMat);
    p.frustumCulled = false;
    rockScene.add(p);
    return p;
  }
  // 尘埃：每一圈多少颗照壁纸量的（主带最密，外圈稀疏）；大小不一，屏幕越往下越大（离你越近）
  // 外圈（右下角）比实测再多一些：壁纸底部被图标挡住了，那里其实有不少
const DUST_HIST = [[-0.1, 0.2, 290], [0.2, 0.3, 419], [0.3, 0.5, 1170], [0.5, 0.65, 567], [0.65, 0.8, 600], [0.8, 0.95, 380], [0.95, 1.25, 260]];
  const total = DUST_HIST.reduce((n, [, , c]) => n + c, 0);
  const N_DUST = 6200; // 整条路上的数量（屏幕上看得到的约一半）
  const rnd = (() => { let s = 7; return () => ((s = (s * 16807) % 2147483647) / 2147483647); })();
  const dust = [];
  for (const [a, b, c] of DUST_HIST) {
    for (let i = 0; i < Math.round(N_DUST * c / total); i++) {
      const big = rnd() < 0.08;
      dust.push({ u: a + rnd() * (b - a), t: rnd(), core: big ? 2.0 + rnd() * 1.8 : 0.8 + Math.pow(rnd(), 2) * 1.2,
        sprite: Math.floor(rnd() * 16), angle: rnd() * 6.283, spinA: (rnd() - 0.5) * 1.2,
        tw: rnd() < 0.45 ? 0.6 + rnd() * 2.2 : 0, ph: rnd() * 6.283, warm: rnd(), off: 2 * rnd() - 1 });
    }
  }
  const dustPts = cloud(dust.length);
  let gapPts = null, gaps = [];
  const pos = [0, 0], col = new THREE.Color(), white = new THREE.Color(1, 0.9, 0.72), gold = new THREE.Color(1, 0.7, 0.34);
  // 内外圈差速：u 0–1.06 对应环半径 0.8–1.46；kepler = 1 时角速度 ∝ r^-1.5（内圈约是外圈的 2.4 倍），0 时整道环一起转。
  // 同样转一圈，外圈在屏幕上的路更长，透视本身就让前景走得快
  const speed = (u) => 0.8 * Math.pow((0.8 + 0.62 * Math.max(0, u)) / 1.13, -1.5 * FLOW.kepler);
  const [pcx, pcy, pr] = PLANET;
  // 逆时针：从左下方（屏幕外）出现，沿前面那段往右上，绕过右肩，沿后面那段往左，最后消失在土星后面（左上，屏幕外）。
  // s.t 是这颗石头在“时间坐标”上的位置，随转动减小；返回可见度 0–1（经过土星边缘时渐隐，不会一下没了）
  function place(attr, i, s, W, H, spinPath) {
    let tau = (s.t - spinPath * speed(s.u)) % 1; if (tau < 0) tau += 1;
    const iu = Math.min(PATH.nu - 1, Math.max(0, Math.round((s.u - PATH.u0) / PATH.du)));
    const t = tOfTau(iu, tau);
    pathAt(s.u + s.off * scatter(t), t, pos);
    const x = pos[0], y = pos[1];
    let vis = 1;
    if (t < 0.5) vis = Math.min(1, Math.max(0, (Math.hypot(x - pcx, y - pcy) - pr) * W / 3)); // 后面那段：被土星挡住
    const X = rockGroupXf.tx + rockGroupXf.s * x * W, Y = rockGroupXf.ty + rockGroupXf.s * y * W;
    attr.position.setXYZ(i, X, -Y, 0);
    s.sx = X; s.sy = Y; s.sHidden = vis < 0.5 || x < 0 || x > 1 || y * W < 0 || y * W > H;
    s.depth = depthSize(t);
    return vis;
  }
  return {
    setFlow(v) { Object.assign(FLOW, v); buildTau(); },
    // GAP：每个一颗彩色碎石，落在自己类别那道带上（edges 里每类的范围）
    setGaps(list) {
      gaps = list;
      if (gapPts) { rockScene.remove(gapPts); gapPts.geometry.dispose(); }
      gapPts = cloud(list.length);
      for (const r of list) {
        r.art = r.art || { u: r.artU, t: Math.random(), sprite: Math.floor(Math.random() * 16), angle: Math.random() * 6.283,
          spinA: (Math.random() - 0.5) * 0.8, off: 0 };
      }
    },
    render({ time, spin, fade, focus, light = false, sky = null, xf = { s: 1, tx: 0, ty: 0 } }) {
      const ratio = renderer.getPixelRatio(), W = innerWidth, H = innerHeight;
      ringU.res.value.set(W * ratio, H * ratio);
      ringU.xf.value.set(xf.s, 0, W); ringU.xfT.value.set(xf.tx, xf.ty);
      rockGroupXf = xf;
      ringU.fade.value = fade;
      ringU.lightMode.value = light ? 1 : 0; ringU.sky.value = sky;
      ringU.flow.value = spin * SPIN_SCALE * FLOW.dash; // 外圈的明暗段沿环流动
      rockCam.right = W; rockCam.bottom = -H; rockCam.updateProjectionMatrix();
      rockMat.uniforms.ratio.value = ratio; rockMat.uniforms.fade.value = fade;
      rockMat.uniforms.lightMode.value = light ? 1 : 0;
      const blending = light ? THREE.NormalBlending : THREE.CustomBlending;
      if (rockMat.blending !== blending) { rockMat.blending = blending; rockMat.needsUpdate = true; }
      const spinPath = spin * SPIN_SCALE / 6.2831853;
      if (paths && tauTab && lineU) {
        const a = dustPts.geometry.attributes, dim = focus >= 0 ? 0.35 : 1;
        dust.forEach((s, i) => {
          const vis = place(a, i, s, W, H, spinPath);
          col.copy(white).lerp(gold, s.warm);
          if (light) col.setRGB(1, .96 - .04*s.warm, .88 - .12*s.warm); // 浅色：亮的奶白、暖金碎石
          a.pcolor.setXYZ(i, col.r * (light ? 1 : 1.5), col.g * (light ? 1 : 1.5), col.b * (light ? 1 : 1.5));
          const near = s.depth; // 远小近大
          a.psize.setX(i, s.core * near / 0.55 * 2 * Math.max(0.3, rockGroupXf.s)); // 石头占点的中间一半，外面是光晕
          a.palpha.setX(i, vis * dim * (s.tw ? 0.55 + 0.45 * Math.sin(time * s.tw + s.ph) : 0.9));
          a.sprite.setX(i, s.sprite); a.angle.setX(i, s.angle + time * s.spinA * 0.3);
        });
        for (const k in a) a[k].needsUpdate = true;
        if (gapPts) {
          const g = gapPts.geometry.attributes;
          gaps.forEach((r, i) => {
            const vis = place(g, i, r.art, W, H, spinPath);
            r.sx = r.art.sx; r.sy = r.art.sy; r.sHidden = r.art.sHidden;
            col.set(r.color);
            if (light) col.convertLinearToSRGB().multiplyScalar(.85);
            g.pcolor.setXYZ(i, col.r * (light ? 1 : 1.5), col.g * (light ? 1 : 1.5), col.b * (light ? 1 : 1.5));
            const near = 0.25 + 0.75 * r.art.depth; // GAP 也远小近大，但远处不会小到点不着
            g.psize.setX(i, (2.6 + 0.8 * r.stab) * r.vary * near * (r.fade > 0.5 && focus >= 0 ? 1.2 : 1) / 0.55 * 2);
            g.palpha.setX(i, vis * (0.1 + 0.9 * r.fade));
            g.sprite.setX(i, r.art.sprite); g.angle.setX(i, r.art.angle + time * r.art.spinA * 0.3);
          });
          for (const k in g) g[k].needsUpdate = true;
        }
      }
      const auto = renderer.autoClear;
      renderer.autoClear = false;
      renderer.render(ringScene, ringCam);
      renderer.render(rockScene, rockCam);
      renderer.autoClear = auto;
    },
  };
}
