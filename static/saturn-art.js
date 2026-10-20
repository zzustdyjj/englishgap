// 近景：星球和细线星环是离线画好的图（scripts/saturn_lab/render_lines.py），拆成三张：
//   saturn-near-base.jpg   除外圈“会闪的线”以外的一切（星球、夜空、内圈连续的亮线）
//   saturn-near-flick.jpg  外圈会时隐时现的那部分线（全亮时的亮度 × 2）
//   saturn-near-data.png   每个像素：沿环角度 phi（R、G 16 位）、它属于哪根线（B，1–255；0 = 不闪）
// 手机上每帧只算“这根线此刻在这一段亮不亮”：明暗随着环转动沿 phi 流动——内圈连续的亮线看不出在转，外圈时隐时现的线
// 一流动就看得出（吸积盘边缘那种感觉）。公式和 render_lines.py 的 dash_at 一致，t=0 时就是离线预览的样子。
// 石头（尘埃、GAP）沿 saturn-ring-paths.bin 里每一圈的路移动：上半段在星球后面（被挡住），下半段挡在星球前面；
// 内圈快、外圈慢。形状是 saturn-rocks.png 里 16 种不规则碎石（make_rocks.py），尘埃暖金白、会闪，GAP 是类别色、不闪。
import * as THREE from "/static/vendor/three.module.min.js";

export const ART = { aspect: 2.1704, edges: [0, 0.2, 0.55, 0.66, 0.78, 0.9, 1.06] };
const V = "v=20261020-rot1";
const PLANET = [-0.5088, 1.4279, 1.2143]; // 星球的圆（屏幕宽为单位，y 向下）
const PATH = { u0: -0.1, du: 0.025, nu: 65, nt: 512 }; // saturn-ring-paths.bin 的排布
const SPIN_SCALE = 2.5; // 环转一弧度，画里走多远（让慢慢的自转也看得出）

const RING_FRAG = `
precision highp float;
uniform sampler2D base, flick, data; uniform vec2 res; uniform float aspect, fade, flow;
float fh(float x) { return fract(sin(x) * 43758.5453); }
void main() {
  vec2 q = vec2(gl_FragCoord.x / res.x, (res.y - gl_FragCoord.y) / res.x);
  vec2 uv = vec2(q.x, q.y / aspect);
  if (uv.y < 0.0 || uv.y > 1.0) { gl_FragColor = vec4(vec3(0.03, 0.04, 0.05), fade); return; }
  vec2 st = vec2(uv.x, 1.0 - uv.y);
  vec3 col = texture2D(base, st).rgb;
  vec4 d = texture2D(data, st);
  float lid = floor(d.b * 255.0 + 0.5);
  if (lid > 0.5) {
    float phi = (d.r * 255.0 * 256.0 + d.g * 255.0) / 65535.0 * 6.2831853 - 3.1415927;
    float freq = 5.0 + 9.0 * fh(lid * 12.9898), phase = fh(lid * 78.233) * 6.283, thr = 0.22 + 0.23 * fh(lid * 37.719);
    float pos = (phi + 3.1415927) / 6.2831853 * freq * 16.0 + phase * 10.0 - flow;
    float i = floor(pos), f = pos - i; f = f * f * (3.0 - 2.0 * f);
    float n0 = fh(lid * 3.17 + mod(i, 256.0) * 1.731), n1 = fh(lid * 3.17 + mod(i + 1.0, 256.0) * 1.731);
    float dash = smoothstep(thr - 0.12, thr + 0.12, mix(n0, n1, f));
    col += texture2D(flick, st).rgb * 0.5 * (0.25 + 0.75 * dash);
  }
  gl_FragColor = vec4(col, fade);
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
uniform sampler2D atlas; uniform float fade;
varying vec3 vColor; varying float vAlpha, vSprite, vAngle;
void main() {
  // 点的中间一半是石头本身，外面是一圈柔和的光晕（壁纸里的碎石是发光的）
  vec2 q = gl_PointCoord - 0.5;
  float r = length(q) * 2.0;
  float halo = exp(-r * r * 9.0) * 0.55;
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
  gl_FragColor = vec4(rgb * vAlpha * fade, a); // 加亮叠在环上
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
    data: { value: tex("saturn-near-data.png", true) },
    res: { value: new THREE.Vector2(1, 1) }, aspect: { value: ART.aspect }, fade: { value: 0 }, flow: { value: 0 },
  };
  const ringScene = new THREE.Scene(), ringCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  ringScene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms: ringU, vertexShader: "void main(){ gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: RING_FRAG, transparent: true, depthTest: false, depthWrite: false,
  })));

  // ---- 石头 ----
  let paths = null;
  fetch(`/static/saturn-ring-paths.bin?${V}`).then((r) => r.arrayBuffer()).then((b) => { paths = new Float32Array(b); });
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
  const atlas = tex("saturn-rocks.png");
  const rockMat = new THREE.ShaderMaterial({
    uniforms: { atlas: { value: atlas }, ratio: { value: 1 }, fade: { value: 0 } },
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
  const DUST_HIST = [[-0.1, 0.2, 290], [0.2, 0.3, 419], [0.3, 0.5, 1170], [0.5, 0.65, 567], [0.65, 0.8, 299], [0.8, 0.95, 58], [0.95, 1.2, 8]];
  const total = DUST_HIST.reduce((n, [, , c]) => n + c, 0);
  const N_DUST = 5200; // 整条路上的数量（屏幕上看得到的约一半）
  const rnd = (() => { let s = 7; return () => ((s = (s * 16807) % 2147483647) / 2147483647); })();
  const dust = [];
  for (const [a, b, c] of DUST_HIST) {
    for (let i = 0; i < Math.round(N_DUST * c / total); i++) {
      const big = rnd() < 0.08;
      dust.push({ u: a + rnd() * (b - a), t: rnd(), core: big ? 2.8 + rnd() * 2.6 : 1.2 + Math.pow(rnd(), 2) * 1.8,
        sprite: Math.floor(rnd() * 16), angle: rnd() * 6.283, spinA: (rnd() - 0.5) * 1.2,
        tw: rnd() < 0.45 ? 0.6 + rnd() * 2.2 : 0, ph: rnd() * 6.283, warm: rnd(), y0: 0.08 * (rnd() - 0.5) });
    }
  }
  const dustPts = cloud(dust.length);
  let gapPts = null, gaps = [];
  const pos = [0, 0], col = new THREE.Color(), white = new THREE.Color(1, 0.9, 0.72), gold = new THREE.Color(1, 0.7, 0.34);
  const speed = (u) => 0.9 / Math.pow(0.6 + Math.max(0, u), 1.5); // 内圈快、外圈慢（只是好看，不是精确的开普勒速度）
  const [pcx, pcy, pr] = PLANET;
  function place(attr, i, s, W, H, spinPath) {
    let t = (s.t + spinPath * speed(s.u)) % 1; if (t < 0) t += 1;
    pathAt(s.u + s.y0 * 0.15, t, pos);
    const x = pos[0], y = pos[1];
    // 后半段（星球后面）经过星球的被挡住；屏幕外的不画
    const hidden = (t < 0.5 && Math.hypot(x - pcx, y - pcy) < pr) || x < -0.02 || x > 1.02 || y * W < -10 || y * W > H + 10;
    attr.position.setXYZ(i, x * W, -y * W, 0);
    s.sx = x * W; s.sy = y * W; s.sHidden = hidden;
    return hidden;
  }
  return {
    // GAP：每个一颗彩色碎石，落在自己类别那道带上（edges 里每类的范围）
    setGaps(list) {
      gaps = list;
      if (gapPts) { rockScene.remove(gapPts); gapPts.geometry.dispose(); }
      gapPts = cloud(list.length);
      for (const r of list) {
        r.art = r.art || { u: r.artU, t: Math.random(), sprite: Math.floor(Math.random() * 16), angle: Math.random() * 6.283,
          spinA: (Math.random() - 0.5) * 0.8, y0: 0 };
      }
    },
    render({ time, spin, fade, focus }) {
      const ratio = renderer.getPixelRatio(), W = innerWidth, H = innerHeight;
      ringU.res.value.set(W * ratio, H * ratio);
      ringU.fade.value = fade;
      ringU.flow.value = spin * SPIN_SCALE * 15; // 外圈的明暗段沿环流动
      rockCam.right = W; rockCam.bottom = -H; rockCam.updateProjectionMatrix();
      rockMat.uniforms.ratio.value = ratio; rockMat.uniforms.fade.value = fade;
      const spinPath = spin * SPIN_SCALE / 6.2831853;
      if (paths) {
        const a = dustPts.geometry.attributes, dim = focus >= 0 ? 0.35 : 1;
        dust.forEach((s, i) => {
          const hidden = place(a, i, s, W, H, spinPath);
          col.copy(white).lerp(gold, s.warm);
          a.pcolor.setXYZ(i, col.r * 1.5, col.g * 1.5, col.b * 1.5);
          const near = 0.75 + 0.5 * Math.min(1, Math.max(0, s.sy / H)); // 越往下越近、越大
          a.psize.setX(i, s.core * near / 0.55 * 2); // 石头占点的中间一半，外面是光晕
          a.palpha.setX(i, hidden ? 0 : dim * (s.tw ? 0.55 + 0.45 * Math.sin(time * s.tw + s.ph) : 0.9));
          a.sprite.setX(i, s.sprite); a.angle.setX(i, s.angle + time * s.spinA * 0.3);
        });
        for (const k in a) a[k].needsUpdate = true;
        if (gapPts) {
          const g = gapPts.geometry.attributes;
          gaps.forEach((r, i) => {
            const hidden = place(g, i, r.art, W, H, spinPath);
            r.sx = r.art.sx; r.sy = r.art.sy; r.sHidden = hidden;
            col.set(r.color);
            g.pcolor.setXYZ(i, col.r * 1.5, col.g * 1.5, col.b * 1.5);
            const near = 0.8 + 0.4 * Math.min(1, Math.max(0, r.sy / H));
            g.psize.setX(i, (2.6 + 0.8 * r.stab) * r.vary * near * (r.fade > 0.5 && focus >= 0 ? 1.2 : 1) / 0.55 * 2);
            g.palpha.setX(i, hidden ? 0 : 0.1 + 0.9 * r.fade);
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
