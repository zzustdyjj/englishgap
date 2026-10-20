// 近景的“画”：一张离线画好的高清图 saturn-near.jpg（scripts/saturn_lab/render_lines.py 生成）。
// 平滑曲线参考壁纸的走向，细线、窄带与星球由代码生成；对像素覆盖的有限线宽积分，减少锯齿。
// 现在只看细线和星球：不画 GAP 点、不画尘埃，环也先不转。
import * as THREE from "/static/vendor/three.module.min.js";

export const ART = { aspect: 2.1704, edges: [0, 0.2, 0.55, 0.66, 0.78, 0.9, 1.06] };

export function createNearArt(renderer) {
  const scene = new THREE.Scene();
  const cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
  const uniforms = { tex: { value: null }, res: { value: new THREE.Vector2(1, 1) }, aspect: { value: ART.aspect }, fade: { value: 0 } };
  const tex = new THREE.TextureLoader().load("/static/saturn-near.jpg?v=20261020-lines3");
  tex.colorSpace = THREE.NoColorSpace; // 原样显示图里的颜色（着色器不做色彩空间换算）
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.anisotropy = 4;
  uniforms.tex.value = tex;
  scene.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
    uniforms, vertexShader: "void main(){ gl_Position = vec4(position.xy, 0.0, 1.0); }",
    // 按屏幕宽度铺满（图是 1080×2344 量的）；屏幕更高时上下延伸夜空
    fragmentShader: `uniform sampler2D tex; uniform vec2 res; uniform float aspect, fade;
      void main() {
        vec2 q = vec2(gl_FragCoord.x / res.x, (res.y - gl_FragCoord.y) / res.x);
        vec2 uv = vec2(q.x, q.y / aspect);
        vec3 c = uv.y >= 0.0 && uv.y <= 1.0 ? texture2D(tex, vec2(uv.x, 1.0 - uv.y)).rgb : vec3(0.03, 0.025, 0.035);
        gl_FragColor = vec4(c, fade);
      }`,
    transparent: true, depthTest: false, depthWrite: false,
  })));
  return {
    toScreen(u, phi, out = {}) { out.x = -99; out.y = -99; out.hidden = true; out.depth = 0; out.front = false; return out; },
    setColors() {},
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
