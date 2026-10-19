// 近景的“画”：不摆真实的 3D 线，而是在屏幕上逐像素算出光（像壁纸那样）。
// 环的形状来自 saturn-ring-field.png：从土星壁纸的细线走向求出的“环坐标”u（内沿 0、金带中线约 0.39、青带 1），
// 以及“环挡在星球前面”“这里有没有环”两张遮罩（scripts/saturn_lab/bake_field.py 生成，只取形状、不取壁纸的像素）。
// 第一步（现在）：只看形状——星球 + 分道色块 + 几条轮廓线，用来和壁纸对照弯法和位置；质感下一步再做。
import * as THREE from "/static/vendor/three.module.min.js";

export const ART = {
  aspect: 2.1704,                       // 场图按这个高宽比量的（屏幕更高 / 更矮时按宽度对齐）
  planet: [-0.5088, 1.4279, 1.2143],    // 星球的圆：圆心、半径（单位：屏幕宽，y 向下）
  edges: [0, 0.2, 0.55, 0.66, 0.78, 0.9, 1.06], // 六道带在 u 上的分界（内到外：金、橙、玫红、紫、蓝、青）
  gold: 0.39,
};

const FRAG = `
precision highp float;
uniform vec2 res; uniform float fade, aspect; uniform vec3 P; uniform vec3 cols[6]; uniform float edges[7];
uniform sampler2D field; uniform vec2 fsize;
float decodeU(vec4 t) { return (t.r * 255.0 * 256.0 + t.g * 255.0) / 65535.0 * 2.25 - 0.5; }
// 场图用最近邻存（16 位拆在两个通道里不能直接插值），这里自己做双线性
void field4(vec2 uv, out float u, out float front, out float here) {
  vec2 p = uv * fsize - 0.5, f = fract(p), b = (floor(p) + 0.5) / fsize, o = 1.0 / fsize;
  vec4 a = texture2D(field, b), c = texture2D(field, b + vec2(o.x, 0.0));
  vec4 d = texture2D(field, b + vec2(0.0, o.y)), e = texture2D(field, b + o);
  u = mix(mix(decodeU(a), decodeU(c), f.x), mix(decodeU(d), decodeU(e), f.x), f.y);
  vec4 m = mix(mix(a, c, f.x), mix(d, e, f.x), f.y);
  front = m.b; here = m.a;
}
void main() {
  vec2 q = vec2(gl_FragCoord.x / res.x, (res.y - gl_FragCoord.y) / res.x); // 屏幕坐标（宽度为 1，y 向下）
  float u, front, here;
  field4(clamp(vec2(q.x, q.y / aspect), 0.0, 1.0), u, front, here);
  // 星球
  vec2 pn = (q - P.xy) / P.z;
  float pd = length(pn), inside = 1.0 - smoothstep(1.0 - fwidth(pd) * 1.5, 1.0, pd);
  vec3 nrm = vec3(pn, sqrt(max(0.0, 1.0 - pd * pd)));
  float diff = max(0.0, dot(nrm, normalize(vec3(0.55, -0.6, 0.55))));
  vec3 planet = mix(vec3(0.32, 0.22, 0.12), vec3(0.93, 0.78, 0.52), pow(diff, 0.9));
  // 环：分道色块（半透明）+ 轮廓线
  vec3 band = cols[0]; float inBand = 0.0;
  for (int i = 0; i < 6; i++) if (u >= edges[i] && u < edges[i + 1]) { band = cols[i]; inBand = 1.0; }
  float aa = fwidth(u) * 1.2;
  float line = 0.0;
  for (int i = 0; i <= 16; i++) { // 每 0.1 一条细线
    float lv = float(i) * 0.1 - 0.2;
    line = max(line, 0.35 * (1.0 - smoothstep(0.0, aa, abs(u - lv))));
  }
  for (int i = 0; i < 3; i++) { // 内沿、金带中线、青带：粗一点、亮一点
    float lv = i == 0 ? 0.0 : i == 1 ? 0.39 : 1.0;
    line = max(line, 1.0 - smoothstep(aa * 1.5, aa * 3.0, abs(u - lv)));
  }
  float show = here * (1.0 - inside + inside * front);
  vec3 sky = vec3(0.02, 0.016, 0.03);
  vec3 col = mix(sky, planet, inside);
  col = mix(col, band * 0.8, show * inBand * 0.55);
  col = mix(col, vec3(1.0), show * line);
  gl_FragColor = vec4(col, fade);
}`;

export function createNearArt(renderer) {
  const scene = new THREE.Scene();
  const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const uniforms = {
    res: { value: new THREE.Vector2(1, 1) }, fade: { value: 0 }, aspect: { value: ART.aspect },
    P: { value: new THREE.Vector3(...ART.planet) }, cols: { value: [] }, edges: { value: ART.edges },
    field: { value: null }, fsize: { value: new THREE.Vector2(360, 781) },
  };
  const tex = new THREE.TextureLoader().load("/static/saturn-ring-field.png", (t) => uniforms.fsize.value.set(t.image.width, t.image.height));
  tex.magFilter = tex.minFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.flipY = false;
  tex.colorSpace = THREE.NoColorSpace;
  uniforms.field.value = tex;
  scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms, vertexShader: "void main(){ gl_Position = vec4(position.xy, 0.0, 1.0); }",
    fragmentShader: FRAG, transparent: true, depthTest: false, depthWrite: false, extensions: { derivatives: true },
  })));
  return {
    // 这一步不画 GAP 点：给一个空的位置换算，调用方照常运行
    toScreen(u, phi, out = {}) { out.x = -99; out.y = -99; out.hidden = true; out.depth = 0; out.front = false; return out; },
    setColors(hexes) { uniforms.cols.value = hexes.map((h) => new THREE.Color(h)); },
    setDots() { return null; },
    render({ fade }) {
      const ratio = renderer.getPixelRatio();
      uniforms.res.value.set(innerWidth * ratio, innerHeight * ratio);
      uniforms.fade.value = fade;
      const auto = renderer.autoClear;
      renderer.autoClear = false;
      renderer.render(scene, cam);
      renderer.autoClear = auto;
    },
  };
}
