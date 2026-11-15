// Iris：一片流动的意识（设计方案 v1 第 6.2 节）。
// 沉睡时整个屏幕是一片缓慢流动的渐变雾，最近几天整理的 GAP 摘要在雾里浮现、淡去；
// 醒来的样子有两种（Iris.setStyle）：
//   lamp（默认）：唤醒时深处的热流分散透出，流层逐渐饱满；没有固定光源或中心。
//                热量沿原有纹理显露，不改变流场方向；各对话状态共用这层醒着的底色。
//   ball：雾向中间聚拢，凝成一团；睡去时再散开（最早的做法）。
// 用法：Iris.mount(容器)，Iris.setMode("sleep" | "awake" | "listening" | "thinking" | "speaking" | "organizing")，
// Iris.level(0..1) 喂音量，Iris.say / markError / rise 放词，Iris.recall([{gap_id, text}]) 设置漂浮的摘要，
// Iris.onTap(fn)（点 Iris 或沉睡时点雾），Iris.onRecallTap(fn)（沉睡时点了某条摘要）。
// 只在看得见时渲染：页面切走、屏幕关掉时停下。

const Iris = (() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const COLORS = [[1, 0.624, 0.263], [1, 0.42, 0.353], [0.91, 0.314, 0.541]]; // #ff9f43 → #ff6b5a → #e8508a
  const ERR = "165, 240, 255";
  const TARGET = {
    // lamp：光有多亮；lampR：光照多大（越大越像凑近了）
    sleep:      { bright: 0.8,  energy: 0, ripple: 0, speed: 0.22, gather: 0, lamp: 0,    lampR: 0.9 },
    awake:      { bright: 1.0,  energy: 0, ripple: 0, speed: 0.25, gather: 1, lamp: 0.68, lampR: 1.05 },
    listening:  { bright: 1.0,  energy: 0, ripple: 0, speed: 0.27, gather: 1, lamp: 0.78, lampR: 1.12 },
    thinking:   { bright: 0.92, energy: 0, ripple: 0, speed: 0.23, gather: 1, lamp: 0.48, lampR: 0.92 },
    speaking:   { bright: 1.0,  energy: 0, ripple: 0, speed: 0.27, gather: 1, lamp: 0.80, lampR: 1.18 },
    organizing: { bright: 0.65, energy: 0, ripple: 0, speed: 0.22, gather: 1, lamp: 0.30, lampR: 0.95 },
  };
  const S = { mode: "sleep", amp: 0, level: 0, wake: 0, flowT: 0, splash: 0, cur: { ...TARGET.sleep }, words: [],
    recall: [], recallNext: 0, recallTimer: 0, running: false, visible: true, pan: 0, style: "lamp", drawnPan: 0, inked: true };
  let host, glCanvas, ov, ctx, hit, gl = null, U = {};
  let W = 0, H = 0, R = 100, CX = 0, CY = 0, dpr = 1, glScale = 0.7, last = 0;
  let tapHandler = null, recallHandler = null;

  const FRAG = `
precision highp float;
uniform vec2 u_res; uniform vec2 u_center; uniform float u_rad; uniform float u_time; uniform float u_flow;
uniform float u_energy; uniform float u_ripple; uniform float u_bright; uniform float u_splash;
uniform float u_wake; uniform float u_gather; uniform float u_light; uniform float u_lamp; uniform float u_lampR;
uniform vec3 u_c1; uniform vec3 u_c2; uniform vec3 u_c3;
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
float fbm(vec3 p){ float a=0.5; float s=0.0; for(int i=0;i<3;i++){ s+=a*snoise(p); p*=2.03; a*=0.5; } return s; }
void main(){
  vec2 frag = vec2(gl_FragCoord.x, u_res.y - gl_FragCoord.y);
  vec2 p = (frag - u_center) / u_rad;
  float d = length(p);
  float T = u_flow;
  float g = u_gather;
  vec2 dir = p / max(d, 1e-4);
  // Iris 的边缘：聚拢时从一大片收成一团
  float wob = snoise(vec3(dir * 1.1, T * 0.3)) * 0.035 + snoise(vec3(dir * 2.3, T * 0.5)) * 0.012;
  wob += (u_energy + u_splash) * 0.08 * snoise(vec3(dir * 1.8, u_time * 2.0));
  float wave = sin(d * 14.0 - u_time * 5.0);
  float edge = mix(4.2, 1.0, g) + wob * g + u_ripple * 0.03 * wave;
  float soft = mix(2.6, 0.05, g);
  float body = smoothstep(edge, edge - soft, d);
  // 颜色：液体内部的流动
  // 空间方向始终稳定，只让雾自身缓慢演变。
  vec2 pr = p;
  vec3 q = vec3(pr * mix(0.45, 0.9, g), T * 0.2);
  float w1 = fbm(q);
  float w2 = fbm(q + vec3(w1 * 1.1, -w1 * 0.9, 0.0) + vec3(0.0, 0.0, T * 0.08));
  float f = 0.5 + 0.55 * w2;
  vec3 col = mix(u_c1, u_c2, smoothstep(0.15, 0.6, f));
  col = mix(col, u_c3, smoothstep(0.55, 0.98, f));
  col = mix(col, u_c3 * 0.55, smoothstep(0.35, 1.05, d) * 0.4 * g);
  col += vec3(1.0, 0.92, 0.82) * exp(-length(p - vec2(-0.32, -0.38)) * 2.4) * 0.28 * g;
  col += u_ripple * 0.10 * max(0.0, wave) * exp(-d * 1.4);
  col = clamp(col, 0.0, 1.0);
  // 沉睡时是一片雾：一缕一缕的，有浓有淡；聚拢时雾变成实心的一团
  vec2 pm = p * mix(1.0, 2.4, g);
  // 不用累计时间乘状态强度，避免切换状态时整片雾突然转动。
  float m1 = fbm(vec3(pm * 0.32 + vec2(0.0, T * 0.04), T * 0.1));
  float m2 = fbm(vec3(pm * 0.55 + vec2(m1 * 1.4, -m1), T * 0.07));
  float mist = smoothstep(0.38, 0.95, 0.5 + 0.8 * m2);   // 一缕一缕的，中间留出空隙
  float density = mix(mist * 0.55, 1.0, g * g);
  // 热量藏在不同深度的流层里：先后透出，没有径向光源、规则光斑或旋转。
  float depth = fbm(vec3(pm * 0.38 + vec2(7.2, -3.8) + m1 * 0.65, T * 0.045));
  float delay = smoothstep(-0.35, 0.35, depth) * 0.42;
  float emerge = smoothstep(delay, delay + 0.58, u_wake);
  float veins = smoothstep(-0.16, 0.38, m2 + depth * 0.42);
  float heat = emerge * veins * (1.0 - g);
  float presence = clamp(u_lamp / 0.68, 0.45, 1.35);
  density += heat * (0.22 + 0.38 * mist) * presence;
  float glow = exp(-max(d - edge, 0.0) * 4.5) * 0.42 * (1.0 - body) * smoothstep(1.45, 1.12, d) * g;
  float a = clamp((body * density + glow) * u_bright, 0.0, 1.0);
  // 深色主题：雾提亮一点，像光透过烟。浅色主题：像宣纸上化开的水彩——不往白里掺（那样只剩一片淡粉），
  // 浓处沉到梅紫、淡处偏杏金，颜色有层次；整体也更实一些，浅底上才看得出流动
  vec3 dayCol = mix(col, vec3(0.93, 0.66, 0.36), (1.0 - smoothstep(0.2, 0.55, f)) * 0.45);
  dayCol = mix(dayCol, vec3(0.58, 0.30, 0.50), smoothstep(0.55, 0.95, f) * 0.55);
  dayCol = mix(dayCol, vec3(0.80, 0.42, 0.40), smoothstep(0.3, 0.9, m2) * 0.25);
  vec3 mistCol = mix(col * 1.35, dayCol, u_light);
  a *= mix(1.0, mix(1.25, 1.0, g), u_light);
  mistCol = mix(mistCol, vec3(1.0, 0.72, 0.38), heat * 0.40); // 暖金色从深处透过流层
  vec3 rgb = mix(mistCol, col, g) * a;
  // 高光沿弯曲的层理展开，暗部仍保留遮挡和纵深。
  float la = heat * (0.10 + mist * 0.24) * presence * body;
  rgb += vec3(1.0, 0.69, 0.36) * la;
  a = clamp(a + la, 0.0, 1.0);
  gl_FragColor = vec4(min(rgb, vec3(a)), a);
}`;

  function initGL() {
    try { gl = glCanvas.getContext("webgl", { premultipliedAlpha: true, antialias: false }); } catch { gl = null; }
    if (!gl) return;
    const sh = (type, src) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    try {
      const prog = gl.createProgram();
      gl.attachShader(prog, sh(gl.VERTEX_SHADER, "attribute vec2 a;void main(){gl_Position=vec4(a,0.0,1.0);}"));
      gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
      gl.linkProgram(prog);
      if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
      gl.useProgram(prog);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(prog, "a");
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      ["u_res", "u_center", "u_rad", "u_time", "u_flow", "u_energy", "u_ripple", "u_bright", "u_splash",
        "u_wake", "u_gather", "u_light", "u_lamp", "u_lampR", "u_c1", "u_c2", "u_c3"].forEach((n) => (U[n] = gl.getUniformLocation(prog, n)));
      gl.uniform3fv(U.u_c1, COLORS[0]);
      gl.uniform3fv(U.u_c2, COLORS[1]);
      gl.uniform3fv(U.u_c3, COLORS[2]);
      gl.clearColor(0, 0, 0, 0);
    } catch (e) {
      console.warn("WebGL 不可用，Iris 改用简化画法", e);
      gl = null;
    }
  }

  function layout() {
    const rect = host.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const d = Math.min(window.devicePixelRatio || 1, 2);
    // 尺寸没变就不动画布：改 width/height 会重新分配并清空画布，正好在滑动开头卡一帧
    if (rect.width === W && rect.height === H && d === dpr) return;
    W = rect.width; H = rect.height;
    dpr = d;
    R = Math.max(64, Math.min(W * 0.27, H * 0.22, 180));
    CX = W / 2; CY = H * 0.44;
    ov.width = Math.round(W * dpr); ov.height = Math.round(H * dpr);
    // 雾铺满整个屏幕：画布和舞台一样大，内部按较低的分辨率画（雾本来就是虚的），省电
    glScale = Math.min(dpr, 1) * 0.7;
    glCanvas.width = Math.round(W * glScale); glCanvas.height = Math.round(H * glScale);
    (host.parentElement || host).style.setProperty("--iris-bottom", `${CY + R * 1.35}px`); // 状态和字幕排在 Iris 下面
    placeHit();
    if (gl) gl.viewport(0, 0, glCanvas.width, glCanvas.height);
  }

  // 可点的区域：沉睡时是整个屏幕（点雾唤醒、点摘要问它），醒着时是 Iris 本身
  function placeHit() {
    if (!hit) return;
    if (S.mode === "sleep") Object.assign(hit.style, { left: "0px", top: "0px", width: `${W}px`, height: `${H}px`, borderRadius: "0" });
    else Object.assign(hit.style, { width: `${R * 2.2}px`, height: `${R * 2.2}px`, left: `${CX - R * 1.1}px`,
      top: `${CY - R * 1.1}px`, borderRadius: "50%" });
  }

  function drawFluid(t) {
    const c = S.cur;
    if (gl) {
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform2f(U.u_res, glCanvas.width, glCanvas.height);
      gl.uniform2f(U.u_center, (CX + S.pan) * glScale, CY * glScale);
      gl.uniform1f(U.u_rad, R * glScale);
      gl.uniform1f(U.u_time, reduce ? t * 0.3 : t);
      gl.uniform1f(U.u_flow, S.flowT);
      gl.uniform1f(U.u_energy, c.energy);
      gl.uniform1f(U.u_ripple, reduce ? 0 : c.ripple);
      gl.uniform1f(U.u_bright, c.bright);
      gl.uniform1f(U.u_splash, S.splash);
      gl.uniform1f(U.u_wake, S.wake);
      gl.uniform1f(U.u_gather, c.gather);
      gl.uniform1f(U.u_light, S.light ? 1 : 0);
      gl.uniform1f(U.u_lamp, c.lamp);
      gl.uniform1f(U.u_lampR, c.lampR);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    } else {
      const r = R * (1 + (1 - c.gather) * 2.2);
      const cx = CX + S.pan;
      const g = ctx.createRadialGradient(cx - r * 0.3, CY - r * 0.35, r * 0.1, cx, CY, r);
      g.addColorStop(0, "#ff9f43"); g.addColorStop(0.6, "#ff6b5a"); g.addColorStop(1, "rgba(232,80,138,0)");
      ctx.globalAlpha = Math.min(1, c.bright * (0.4 + 0.6 * c.gather + S.wake * 0.25));
      ctx.fillStyle = g;
      ctx.beginPath(); ctx.arc(cx, CY, r, 0, Math.PI * 2); ctx.fill();
      ctx.globalAlpha = 1;
    }
  }

  // ---------- 词语 ----------
  const STOP = new Set(("i a an the to of and or but so is am are was were be been my your me you it its in on at for with " +
    "that this do did does have has had not just really very can could would should will um uh oh yeah ok okay").split(" "));
  const MAX_FLOWING = 34;

  function addWord(text, kind, phase = "fall") {
    const ang = -Math.PI / 2 + (Math.random() - 0.5) * 1.6;
    const w = { text, kind, age: 0, alpha: 0, size: 1, dot: 0, phase, p: 0,
      x: Math.cos(ang) * 1.6, y: Math.sin(ang) * 1.6, tx: (Math.random() - 0.5) * 0.9, ty: (Math.random() - 0.5) * 0.7 };
    if (phase === "flow") Object.assign(w, { x: w.tx, y: w.ty, alpha: 0, age: 30 });
    if (phase === "rise") Object.assign(w, { x: (Math.random() - 0.5) * 0.5, y: 0.15 });
    S.words.push(w);
    const flowing = S.words.filter((v) => v.kind !== "error" && v.phase === "flow");
    if (flowing.length > MAX_FLOWING) S.words.splice(S.words.indexOf(flowing[0]), 1);
    return w;
  }
  const contentWords = (text) => (text.match(/[A-Za-z][A-Za-z'’-]*/g) || []).filter((w) => w.length > 2 && !STOP.has(w.toLowerCase()));
  const ease = (x) => 1 - Math.pow(1 - x, 3);

  // 沉睡时漂在雾里的摘要：同时漂 4～5 条，每条浮现、漂一会儿、淡去，换下一条
  function spawnRecall() {
    if (S.callActive || !S.recall.length || S.mode !== "sleep") return;
    const shown = S.words.filter((w) => w.phase === "memory");
    if (shown.length >= Math.min(5, S.recall.length)) return;
    const item = S.recall[S.recallNext++ % S.recall.length];
    if (shown.some((w) => w.item === item)) return;
    const spanX = Math.min(1.3, (W / 2 - 60) / R), spanY = Math.min(1.9, (H * 0.4) / R);
    let x, y, tries = 0;
    do { // 别和已有的叠在一起
      x = (Math.random() * 2 - 1) * spanX;
      y = (Math.random() * 2 - 1) * spanY;
    } while (tries++ < 12 && shown.some((w) => Math.abs(w.x - x) < 0.9 && Math.abs(w.y - y) < 0.35));
    S.words.push({ text: item.text, kind: "memory", item, phase: "memory", age: 0, life: 9 + Math.random() * 4,
      x, y, alpha: 0, size: 1 });
  }

  function updateWords(dt) {
    if (S.callActive) { S.words=[]; return; }
    const c = S.cur, T = S.flowT;
    S.recallTimer -= dt;
    if (S.recallTimer <= 0) { spawnRecall(); S.recallTimer = 1.6; }
    for (let i = S.words.length - 1; i >= 0; i--) {
      const w = S.words[i];
      w.age += dt;
      if (w.phase === "memory") {
        const leaving = S.mode !== "sleep";
        w.x += 0.04 * Math.sin(w.y * 1.3 + T * 0.4) * dt;
        w.y -= 0.025 * dt;
        const life = w.life;
        const want = leaving ? 0 : w.age < 1.5 ? w.age / 1.5 : w.age > life - 2 ? Math.max(0, (life - w.age) / 2) : 1;
        w.alpha += (want * 0.75 - w.alpha) * Math.min(1, dt * (leaving ? 6 : 2));
        if ((leaving && w.alpha < 0.02) || w.age > life) S.words.splice(i, 1);
        continue;
      }
      if (w.phase === "fall") {
        w.p = Math.min(1, w.p + dt / 0.95);
        const e = ease(w.p);
        w.fx = w.fx ?? w.x; w.fy = w.fy ?? w.y;
        w.x = w.fx + (w.tx - w.fx) * e; w.y = w.fy + (w.ty - w.fy) * e;
        w.alpha = Math.min(1, w.p * 2);
        w.size = 1.25 - 0.25 * e;
        if (w.p >= 1) { w.phase = "flow"; w.age = 0; S.splash = Math.min(0.08, S.splash + 0.02); }
      } else if (w.phase === "flow") {
        const sp = c.speed * (reduce ? 0.3 : 1);
        let vx = 0.07 * sp * (Math.sin(w.y * 2.1 + T * 0.7) + Math.sin((w.x + w.y) * 1.3 - T * 0.5));
        let vy = 0.07 * sp * (Math.cos(w.x * 1.8 - T * 0.6) + Math.cos((w.x - w.y) * 1.5 + T * 0.4));
        // 词语只随局部微流漂移，不绕中心公转。
        const r = Math.hypot(w.x, w.y);
        if (r > 0.7) { vx -= w.x * (r - 0.7) * 2.2; vy -= w.y * (r - 0.7) * 2.2; }
        w.x += vx * dt; w.y += vy * dt;
        // 今天说过的词只在 Iris 醒着时显出来（沉睡时整个屏幕是雾，没有那一团）
        const base = S.mode === "sleep" ? 0 : S.mode === "organizing" ? 0.1 : 0.42;
        const fresh = Math.max(0, 1 - w.age / 7);
        const want = (w.kind === "error" ? base + 0.14 : base) * Math.max(c.gather, c.lamp) + fresh * 0.5;
        w.alpha += (want - w.alpha) * Math.min(1, dt * 2);
      } else if (w.phase === "settle") {
        w.p = Math.min(1, w.p + dt / 2.6);
        w.x += (w.sx - w.x) * Math.min(1, dt * 1.6);
        w.y += (0.62 - w.y) * Math.min(1, dt * 1.2);
        w.dot = ease(Math.max(0, w.p));
        w.alpha = w.p < 0.85 ? 0.9 : 0.9 * (1 - (w.p - 0.85) / 0.15);
        if (w.p >= 1) { w.phase = "flow"; w.kind = "error"; w.alpha = 0; w.dot = 0; w.x = w.tx; w.y = w.ty; }
      } else if (w.phase === "rise") {
        w.y -= dt * 0.32;
        w.x += Math.sin(w.age * 1.7 + w.y * 3) * dt * 0.05;
        w.alpha = w.y > -0.9 ? Math.min(0.85, w.age * 1.6) : Math.max(0, w.alpha - dt * 1.4);
        if (w.y < -1.4 || (w.alpha <= 0 && w.age > 1)) S.words.splice(i, 1);
      }
    }
  }

  function drawWords() {
    // 通话只显示消息和字幕；历史摘要、旧词与迟到的词动画不得盖在收音背景上。
    if (S.callActive || S.mode !== "sleep") return false;
    const fs = Math.max(13, R * 0.13);
    const away = Math.max(0, 1 - Math.abs(S.pan) / (W * 0.12)); // 划走到一半时，雾里的字已经淡没了，只剩雾
    if (away <= 0.01) return false;
    let inked = false;
    ctx.globalAlpha = away;
    for (const w of S.words) {
      if (w.alpha <= 0.01) continue;
      inked = true;
      const x = CX + S.pan + w.x * R, y = CY + w.y * R;
      ctx.save();
      if (w.phase === "settle" && w.dot > 0.6) {
        ctx.fillStyle = `rgba(${ERR}, ${w.alpha})`;
        ctx.shadowColor = `rgba(${ERR}, 0.9)`;
        ctx.shadowBlur = 12;
        ctx.beginPath(); ctx.arc(x, y, 2.5 + 2 * (1 - w.dot), 0, Math.PI * 2); ctx.fill();
        ctx.restore();
        continue;
      }
      const memory = w.phase === "memory";
      const size = memory ? Math.max(15, R * 0.12) : fs * w.size * (w.phase === "settle" ? 1 - w.dot * 0.6 : 1);
      ctx.font = `italic ${size}px "Instrument Serif", Georgia, "Times New Roman", serif`;
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      if (memory) {
        ctx.fillStyle = S.light ? `rgba(70, 38, 48, ${w.alpha})` : `rgba(255, 244, 236, ${w.alpha})`;
        ctx.shadowColor = S.light ? "rgba(255, 255, 255, 0.9)" : "rgba(255, 150, 110, 0.7)";
        ctx.shadowBlur = 14;
        const width = ctx.measureText(w.text).width;
        w.box = { x0: x - width / 2 - 10, x1: x + width / 2 + 10, y0: y - size, y1: y + size }; // 点击范围
      } else if (w.kind === "error") {
        ctx.fillStyle = `rgba(${ERR}, ${w.alpha})`;
        ctx.shadowColor = `rgba(${ERR}, 0.8)`;
        ctx.shadowBlur = 10;
      } else if (w.kind === "ai") {
        ctx.fillStyle = `rgba(242, 232, 255, ${w.alpha})`;
      } else {
        ctx.fillStyle = `rgba(255, 246, 238, ${w.alpha})`;
        ctx.shadowColor = "rgba(40, 10, 20, 0.35)";
        ctx.shadowBlur = 6;
      }
      ctx.fillText(w.text, x, y);
      ctx.restore();
    }
    ctx.globalAlpha = 1;
    return inked;
  }

  function frame(ms) {
    if (!S.running) return;
    // 沉睡时雾流得很慢，每秒画 30 次肉眼看不出差别，GPU 省一半（手机不发热，就不会降频卡顿）；
    // 醒着、在划、有字在落时照常每帧画
    const busy = S.mode !== "sleep" || S.pan !== S.drawnPan || S.words.some((w) => w.phase !== "memory" && w.phase !== "flow");
    if (!busy && ms - last < 30) return void requestAnimationFrame(frame);
    S.drawnPan = S.pan;
    const t = ms / 1000, dt = Math.min(0.05, (ms - last) / 1000);
    last = ms;
    const talking = S.mode === "listening" || S.mode === "speaking";
    // 平滑真实音量；静音时保持柔光，不用快速的假音量闪动。
    const target = talking ? Math.min(1, Math.max(0, S.level)) : 0;
    const response = target > S.amp ? 2.0 : 0.9;
    S.amp += (target - S.amp) * (1 - Math.exp(-dt * response));
    // 约四秒渐醒；倾听/思考/说话之间切换不重新唤醒。
    const wakeTarget = S.style === "lamp" && S.mode !== "sleep" ? 1 : 0;
    S.wake += (wakeTarget - S.wake) * (1 - Math.exp(-dt * (wakeTarget ? 0.75 : 0.55)));
    const tgt = { ...TARGET[S.mode] };
    const breath = reduce ? 0 : Math.sin(S.flowT * 3.0) * 0.025;
    if (S.style === "lamp") {
      tgt.gather = 0;
      if (S.mode === "listening") {
        tgt.lampR += S.amp * 0.14;
        tgt.lamp += S.amp * 0.08;
      }
      if (S.mode === "speaking") {
        tgt.lamp += S.amp * 0.14 + breath;
        tgt.lampR += S.amp * 0.18 + breath;
      }
      if (S.mode === "awake") tgt.lampR += breath;
    } else {
      tgt.lamp = 0;
      // 旧的球形样式也保持缓慢呼吸，不使用高频波纹。
      if (talking) tgt.bright += S.amp * 0.08;
    }
    if (S.dim) { tgt.bright *= 0.7; tgt.energy = 0; tgt.lamp *= 0.45; }
    const k = 1 - Math.exp(-dt * 1.15);
    for (const key in tgt) {
      // 聚拢和散开慢一点，看得出“凝成”“散去”的过程
      const kk = key === "gather" ? Math.min(1, dt * (tgt.gather > S.cur.gather ? 1.6 : 0.9)) : k;
      S.cur[key] += (tgt[key] - S.cur[key]) * kk;
    }
    S.flowT += dt * S.cur.speed * (reduce ? 0.3 : 1);
    S.splash *= Math.pow(0.04, dt);
    updateWords(dt);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (S.inked) ctx.clearRect(0, 0, W, H); // 字那一层是全屏高清画布：上一帧没字就不用擦
    drawFluid(t);
    S.inked = drawWords();
    requestAnimationFrame(frame);
  }

  function run() {
    const want = S.visible && !document.hidden && host && host.offsetParent !== null;
    if (want && !S.running) {
      S.running = true;
      layout();
      requestAnimationFrame((ms) => { last = ms; frame(ms); });
    } else if (!want) {
      S.running = false;
    }
  }

  function onHit(e) {
    e.stopPropagation();
    if (!S.callActive && S.mode === "sleep") {
      const rect = host.getBoundingClientRect();
      const x = e.clientX - rect.left, y = e.clientY - rect.top;
      const w = S.words.find((v) => v.phase === "memory" && v.alpha > 0.15 && v.box
        && x >= v.box.x0 && x <= v.box.x1 && y >= v.box.y0 && y <= v.box.y1);
      if (w && recallHandler) return recallHandler(w.item);
    }
    tapHandler?.(e);
  }

  return {
    mount(el) {
      host = el;
      glCanvas = Object.assign(document.createElement("canvas"), { className: "iris-gl" });
      ov = Object.assign(document.createElement("canvas"), { className: "iris-overlay" });
      hit = Object.assign(document.createElement("button"), { className: "iris-hit", type: "button" });
      hit.setAttribute("aria-label", "唤醒 Iris");
      hit.addEventListener("click", onHit);
      glCanvas.setAttribute("aria-hidden", "true");
      ov.setAttribute("aria-hidden", "true");
      host.append(glCanvas, ov, hit);
      ctx = ov.getContext("2d");
      initGL();
      layout();
      addEventListener("resize", layout);
      document.addEventListener("visibilitychange", run);
    },
    show(on) { S.visible = on; run(); if (on) layout(); },
    setCallActive(on) {
      S.callActive=!!on;
      // Immediately clear even while animation is suspended in the background.
      if(on){
        S.words=[];
        if(ctx){ctx.save();ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,ov.width,ov.height);ctx.restore();S.inked=false;}
      }
    },
    setMode(m) {
      if (!TARGET[m] || S.mode === m) return;
      S.mode = m;
      hit.setAttribute("aria-label", m === "sleep" ? "唤醒 Iris" : "Iris");
      placeHit();
      if (m === "organizing") {
        const errs = S.words.filter((w) => w.kind === "error" && w.phase === "flow");
        errs.forEach((w, i) => Object.assign(w, { phase: "settle", p: -i * 0.12, sx: (i - (errs.length - 1) / 2) * 0.16 }));
      }
      if (m === "sleep") S.recallTimer = 2.5; // 散开以后，摘要再慢慢浮现
    },
    get mode() { return S.mode; },
    level(v) { S.level = v; },
    dim(on) { S.dim = on; },
    // 左右划时雾跟着慢慢挪（视差）：前景走多少，雾只走一部分
    pan(px) { S.pan = px; },
    // 醒来的样子："lamp" 雾中的光 / "ball" 凝成一团
    setStyle(st) { S.style = st === "ball" ? "ball" : "lamp"; },
    get style() { return S.style; },
    // 你说的话：只放实词，像墨滴落进去
    say(text, stagger = 260) {
      contentWords(text).slice(0, 12).forEach((w, i) => setTimeout(() => addWord(w, "you"), i * stagger));
    },
    // 纠错标出的词：已经落进去的变成微光；没找到就补一个
    markError(text) {
      const words = contentWords(text).concat((text.match(/\b[a-z]{1,2}\b/gi) || []));
      if (!words.length) return;
      const recent = S.words.filter((w) => w.kind === "you").slice(-14);
      let hitAny = false;
      for (const word of words) {
        const w = recent.find((x) => x.text.toLowerCase() === word.toLowerCase());
        if (w) { w.kind = "error"; hitAny = true; }
      }
      if (!hitAny) addWord(text.slice(0, 24), "error");
    },
    rise(text) { contentWords(text).slice(0, 8).forEach((w, i) => setTimeout(() => addWord(w, "ai", "rise"), i * 220)); },
    // 醒着时 Iris 里流动的：今天说过的词
    seed(words, errors = []) {
      S.words = S.words.filter((w) => w.phase === "memory");
      const unique = [...new Map(words.map((w) => [w.toLowerCase(), w])).values()]; // 同一个词只留一个
      unique.slice(-24).forEach((w) => addWord(w, "you", "flow"));
      errors.slice(-6).forEach((w) => addWord(w, "error", "flow"));
    },
    // 沉睡时漂在雾里的：最近几天整理的 GAP 摘要
    recall(items) {
      S.recall = items || [];
      S.recallNext = 0;
      S.words = S.words.filter((w) => w.phase !== "memory");
      S.recallTimer = 0.4;
    },
    contentWords,
    onTap(fn) { tapHandler = fn; },
    // 主题：浅色时雾更淡、摘要用深色字
    setTheme(light) { S.light = !!light; },
    onRecallTap(fn) { recallHandler = fn; },
  };
})();
