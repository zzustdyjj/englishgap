// 精听模式（原型）：听素材，卡住了就说，Iris 照着备好的底稿讲，并放原声片段。
// 录音、WAV 编码、逐段播放合成语音的写法和 app.js 的语音对话相同（原型阶段先复制一份，定下来再抽成共用模块）。

const $ = (id) => document.getElementById(id);
const fmt = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const state = { doc: null, id: null, history: [], busy: false, rate: 1, showText: false, revealed: new Set(), cur: -1 };

// ---------- 素材播放 ----------
const main = new Audio();      // 素材本身：停下的位置就是"他卡住的地方"
const clipAu = new Audio();    // Iris 放的原声片段：用另一个播放器，不动素材的进度
main.preload = clipAu.preload = "auto";

function sentenceAt(t) {
  const s = state.doc.sentences;
  let k = 0;
  for (let i = 0; i < s.length; i++) if (s[i].start <= t + 0.05) k = i;
  return k;
}

function renderPlayer() {
  const { sentences, duration } = state.doc;
  const segs = $("segs");
  segs.innerHTML = "";
  sentences.forEach((s, k) => {
    const b = document.createElement("button");
    b.type = "button";
    b.style.flexGrow = String(Math.max(s.end - s.start, 0.6));
    b.title = `第 ${s.i} 句`;
    b.setAttribute("aria-label", `跳到第 ${s.i} 句`);
    b.innerHTML = `<i></i><b>${s.i}</b>`;
    b.addEventListener("click", () => seek(s.start - 0.15, true));
    segs.append(b);
  });
  const box = $("text");
  box.innerHTML = "";
  sentences.forEach((s, k) => {
    const d = document.createElement("div");
    d.className = "sent";
    d.innerHTML = `<span class="n">${s.i}</span><div><div class="en blur"></div><div class="zh" hidden></div></div>`;
    d.querySelector(".en").textContent = s.en;
    d.querySelector(".zh").textContent = s.zh || "";
    d.addEventListener("click", () => {  // 盲听：点一句才露出这一句；再点跳过去播放
      if (!state.revealed.has(k)) { state.revealed.add(k); paintText(); } else seek(s.start - 0.15, true);
    });
    box.append(d);
  });
  $("time").textContent = `0:00 / ${fmt(duration)}`;
  paintText();
}

function paintText() {
  [...$("text").children].forEach((d, k) => {
    const open = state.revealed.has(k);
    d.querySelector(".en").classList.toggle("blur", !open);
    d.querySelector(".zh").hidden = !open;
    d.classList.toggle("on", k === state.cur);
  });
}

function tick() {
  if (!state.doc) return;
  const t = main.currentTime || 0;
  const k = sentenceAt(t);
  $("time").textContent = `${fmt(t)} / ${fmt(state.doc.duration)}`;
  [...$("segs").children].forEach((b, i) => {
    const s = state.doc.sentences[i];
    const next = state.doc.sentences[i + 1]?.start ?? state.doc.duration;
    const p = Math.max(0, Math.min(1, (t - s.start) / Math.max(next - s.start, 0.1)));
    b.querySelector("i").style.width = `${p * 100}%`;
    b.classList.toggle("on", i === k);
  });
  if (k !== state.cur) { state.cur = k; paintText(); }
  $("where").textContent = `第 ${state.doc.sentences[k].i} 句`;
}
main.addEventListener("timeupdate", tick);
main.addEventListener("play", () => setPlayIcon(true));
main.addEventListener("pause", () => setPlayIcon(false));

function setPlayIcon(on) {
  $("playicon").innerHTML = on ? '<path d="M7 4.5h3.5v15H7zM13.5 4.5H17v15h-3.5z"/>' : '<path d="M7 4.5v15l13-7.5z"/>';
  $("play").setAttribute("aria-label", on ? "暂停" : "播放");
}

function seek(t, play = false) {
  main.currentTime = Math.max(0, t);
  tick();
  if (play) { stopIris(); main.play().catch(() => {}); }
}

$("play").addEventListener("click", () => {
  unlockAudio();
  if (main.paused) { stopIris(); main.play().catch(() => {}); } else main.pause();
});
$("prev").addEventListener("click", () => {
  const k = sentenceAt(main.currentTime);
  const s = state.doc.sentences;
  const target = main.currentTime - s[k].start > 1.2 ? k : Math.max(0, k - 1);  // 句中按：回到本句开头
  seek(s[target].start - 0.15, true);
});
$("next").addEventListener("click", () => {
  const k = Math.min(state.doc.sentences.length - 1, sentenceAt(main.currentTime) + 1);
  seek(state.doc.sentences[k].start - 0.15, true);
});
$("speed").addEventListener("click", () => {
  const rates = [1, 0.85, 0.7];
  state.rate = rates[(rates.indexOf(state.rate) + 1) % rates.length];
  main.playbackRate = state.rate;
  $("speed").textContent = `${state.rate}×`;
});
$("show").addEventListener("click", () => {
  state.showText = !state.showText;
  $("text").hidden = !state.showText;
  $("show").textContent = state.showText ? "收起" : "原文";
});

// ---------- Iris 说话（服务端逐段合成的 PCM）和放原声片段 ----------
const pcm = { ctx: null, next: 0, sources: new Set() };
let pending = [];        // 这一轮回复里的暗号：说完话再依次执行
let streamDone = true;

function pcmContext() {
  if (!pcm.ctx) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    pcm.ctx = new Ctx();
  }
  if (pcm.ctx.state === "suspended") pcm.ctx.resume().catch(() => {});
  return pcm.ctx;
}
let unlocked = false;
function unlockAudio() {  // 手机浏览器只允许在点击时开始出声：第一次点击先解锁
  pcmContext();
  if (unlocked) return;
  unlocked = true;
  clipAu.src = `/api/listen/${state.id}/audio`;
  clipAu.load();
}

function playPcm(b64, rate) {
  const ctx = pcmContext();
  if (!ctx) return;
  const bin = atob(b64);
  const n = bin.length >> 1;
  if (!n) return;
  const buf = ctx.createBuffer(1, n, rate);
  const ch = buf.getChannelData(0);
  for (let i = 0; i < n; i++) {
    let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8);
    if (v >= 0x8000) v -= 0x10000;
    ch[i] = v / 0x8000;
  }
  const src = ctx.createBufferSource();
  src.buffer = buf;
  src.connect(ctx.destination);
  const at = Math.max(ctx.currentTime + 0.05, pcm.next);
  src.start(at);
  pcm.next = at + buf.duration;
  pcm.sources.add(src);
  src.onended = () => { pcm.sources.delete(src); runPending(); };
  setStatus("Iris 在说 · 点下面按钮可以打断");
}

let clipTimer = null, clipStop = null;
function playClip(start, end, rate) {
  return new Promise((resolve) => {
    clipAu.pause();
    if (!clipAu.src) clipAu.src = `/api/listen/${state.id}/audio`;
    const go = () => {
      clipAu.currentTime = Math.max(0, start);
      clipAu.playbackRate = rate;
      clipAu.play().catch(() => resolve());
      const ms = ((end - start) / rate) * 1000 + 250;
      clipStop = () => { clearTimeout(clipTimer); clipAu.pause(); clipStop = null; resolve(); };
      clipTimer = setTimeout(() => clipStop && clipStop(), ms);
    };
    if (clipAu.readyState >= 1) go(); else clipAu.addEventListener("loadedmetadata", go, { once: true });
    setStatus(`${rate < 1 ? "慢放" : "原声"} ${start.toFixed(1)}–${end.toFixed(1)} 秒`);
  });
}

let running = false;
async function runPending() {
  // 等这一轮的话说完（流结束、合成的声音都放完），再依次放片段、接着播放
  if (running || !streamDone || pcm.sources.size) return;
  if (!pending.length) { if (!state.busy) setStatus(""); return; }
  running = true;
  while (pending.length) {
    const m = pending.shift();
    if (m.kind === "clip") await playClip(m.start, m.end, m.rate);
    else if (m.kind === "resume") { setStatus(""); main.play().catch(() => {}); }
  }
  running = false;
  if (main.paused) setStatus("");
}

function stopIris() {
  pending = [];
  pcm.sources.forEach((s) => { try { s.stop(); } catch {} });
  pcm.sources.clear();
  pcm.next = 0;
  if (clipStop) clipStop();
  clipAu.pause();
}

// ---------- 录音（16kHz 单声道 WAV） ----------
const rec = { stream: null, ctx: null, node: null, chunks: [], startedAt: 0 };

async function startRecording() {
  if (!navigator.mediaDevices?.getUserMedia) { setStatus("这个页面用不了麦克风：请用 https 地址或本机打开"); return false; }
  try {
    rec.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch { setStatus("没有麦克风权限，请在浏览器设置里允许"); return false; }
  rec.ctx = new (window.AudioContext || window.webkitAudioContext)();
  const source = rec.ctx.createMediaStreamSource(rec.stream);
  rec.node = rec.ctx.createScriptProcessor(4096, 1, 1);
  rec.chunks = [];
  rec.node.onaudioprocess = (e) => rec.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  source.connect(rec.node);
  rec.node.connect(rec.ctx.destination);
  rec.startedAt = Date.now();
  return true;
}

function stopRecording() {
  if (!rec.ctx) return null;
  rec.node.disconnect();
  rec.stream.getTracks().forEach((t) => t.stop());
  const rate = rec.ctx.sampleRate;
  rec.ctx.close();
  rec.ctx = null;
  const len = rec.chunks.reduce((n, c) => n + c.length, 0);
  const all = new Float32Array(len);
  let o = 0;
  for (const c of rec.chunks) { all.set(c, o); o += c.length; }
  const ratio = rate / 16000;
  const out = new Float32Array(Math.floor(all.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const a = Math.floor(i * ratio), b = Math.min(Math.floor((i + 1) * ratio), all.length);
    let s = 0;
    for (let j = a; j < b; j++) s += all[j];
    out[i] = s / Math.max(b - a, 1);
  }
  let loud = 0;  // 和服务端一样的标准：30ms 一帧，超过 150/32768 的帧加起来不到 0.2 秒算没说话
  const step = 480;
  for (let i = 0; i + step <= out.length; i += step) {
    let sum = 0;
    for (let j = i; j < i + step; j++) sum += out[j] * out[j];
    if (sum / step >= (150 / 32768) ** 2) loud++;
  }
  return { wav: encodeWav(out, 16000), speech: loud * 0.03 };
}

function encodeWav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

// ---------- 问 Iris ----------
function setStatus(t) { $("status").textContent = t; }

function bubble(cls, text, at) {
  $("hint")?.remove();
  const d = document.createElement("div");
  d.className = `msg ${cls}`;
  if (at) { const a = document.createElement("span"); a.className = "at"; a.textContent = at; d.append(a); }
  const t = document.createElement("span");
  t.textContent = text;
  d.append(t);
  $("talk").append(d);
  $("talk").scrollTop = $("talk").scrollHeight;
  return d;
}

function clipChip(box, m) {  // 回复里放过的片段：留个按钮，可以再点着听
  const b = document.createElement("button");
  b.type = "button";
  b.className = "clip";
  b.textContent = `${m.rate < 1 ? "慢放" : "▶"} ${m.start.toFixed(1)}–${m.end.toFixed(1)}s`;
  b.addEventListener("click", () => { unlockAudio(); stopIris(); main.pause(); playClip(m.start, m.end, m.rate); });
  box.append(b);
}

async function ask({ wav = null, text = "" }) {
  if (state.busy) return;
  state.busy = true;
  stopIris();
  main.pause();
  const pos = main.currentTime || 0;
  const k = sentenceAt(pos);
  const where = `停在 ${fmt(pos)} · 第 ${state.doc.sentences[k].i} 句`;
  const mine = bubble("me", text || "…", where);
  const iris = bubble("iris", "");
  const said = iris.querySelector("span:last-child");
  setStatus("Iris 在想…");
  $("mic").classList.add("busy");
  pending = [];
  streamDone = false;
  const form = new FormData();
  form.append("pos", String(pos));
  form.append("history", JSON.stringify(state.history.slice(-12)));
  if (wav) form.append("audio", wav, "ask.wav");
  if (text) form.append("text", text);
  let reply = "", user = text;
  try {
    const res = await fetch(`/api/listen/${state.id}/ask`, { method: "POST", body: form });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `出错了（${res.status}）`);
    const reader = res.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const chunk = buf.slice(0, i);
        buf = buf.slice(i + 2);
        if (!chunk.startsWith("data: ")) continue;
        const ev = JSON.parse(chunk.slice(6));
        if (ev.type === "transcript") { user = ev.text; mine.querySelector("span:last-child").textContent = ev.text || "（没转写出来）"; }
        else if (ev.type === "sentence") { said.textContent += (said.textContent ? "" : "") + ev.text; $("talk").scrollTop = $("talk").scrollHeight; }
        else if (ev.type === "pcm") playPcm(ev.data, ev.rate);
        else if (ev.type === "marker") {
          if (ev.kind === "clip" || ev.kind === "resume") pending.push(ev);
          if (ev.kind === "clip") clipChip(iris, ev);
          if (ev.kind === "resume") said.textContent += " ▶";
        } else if (ev.type === "done") reply = ev.reply;
        else if (ev.type === "error") throw new Error(ev.detail);
      }
    }
    state.history.push({ role: "user", text: user || "（说了一句，没转写出来）" }, { role: "assistant", text: reply });
  } catch (err) {
    said.textContent = err.message || "出错了，再试一次";
    pending = [];
  } finally {
    state.busy = false;
    streamDone = true;
    $("mic").classList.remove("busy");
    setStatus(pcm.sources.size ? "Iris 在说 · 点下面按钮可以打断" : "");
    runPending();
  }
}

$("mic").addEventListener("click", async () => {
  unlockAudio();
  if (rec.ctx) {  // 第二次点：说完了，发出去
    const secs = (Date.now() - rec.startedAt) / 1000;
    const r = stopRecording();
    $("mic").classList.remove("rec");
    $("mic").textContent = "卡住了？点这里说";
    if (secs < 0.6 || !r || r.speech < 0.2) { setStatus("没听到你说话，再点一次说说看"); return; }
    ask({ wav: r.wav });
    return;
  }
  if (state.busy) return;
  stopIris();
  main.pause();  // 一点就停：停下的位置就是卡住的地方
  if (!(await startRecording())) return;
  $("mic").classList.add("rec");
  $("mic").textContent = "● 说完再点一下";
  setStatus(`停在 ${fmt(main.currentTime)}，说吧：哪里没听出来？`);
});

$("chips").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-say]");
  if (!b || rec.ctx) return;
  unlockAudio();
  ask({ text: b.dataset.say });
});

// ---------- 进入 ----------
async function boot() {
  const id = decodeURIComponent(location.hash.slice(1));
  if (!id) {
    $("pick").hidden = false;
    const items = await (await fetch("/api/listen")).json();
    $("items").innerHTML = items.length ? "" : '<p class="hint">还没有素材。用 prep_listen.py 准备一段。</p>';
    items.forEach((it) => {
      const a = document.createElement("a");
      a.href = `#${encodeURIComponent(it.id)}`;
      a.innerHTML = "<strong></strong><small></small>";
      a.querySelector("strong").textContent = it.title;
      a.querySelector("small").textContent = `${Math.round(it.duration)} 秒 · ${it.sentences} 句`;
      $("items").append(a);
    });
    return;
  }
  const res = await fetch(`/api/listen/${encodeURIComponent(id)}`);
  if (!res.ok) { $("pick").hidden = false; $("items").innerHTML = '<p class="hint">没有这段素材</p>'; return; }
  state.doc = await res.json();
  state.id = id;
  $("title").textContent = state.doc.title;
  document.title = `${state.doc.title} · 精听`;
  main.src = `/api/listen/${encodeURIComponent(id)}/audio`;
  $("room").hidden = false;
  $("room").style.display = "contents";
  renderPlayer();
}
window.addEventListener("hashchange", () => location.reload());
$("room").style.display = "none";
boot();
