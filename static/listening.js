// 精听：对话里贴一个视频链接 → 服务器下载音频、识别出每句话 → 对话上方浮出按句分段的进度条。
// 听到卡住的地方点「卡住了」（或直接开口），Iris 知道停在哪一句，回答里直接放原声片段，说"继续"就接着放。
// 依赖 app.js 里的全局函数：h、api、jsonBody、toast、ensureConversation、useMaterial、currentPage、
// hf / pauseMic / wakeIris（免按键语音）、unlockAudio。

const Listen = (() => {
  const audio = new Audio();  // 资料本身：停下的位置就是"卡住的地方"
  audio.preload = "auto";
  const st = { id: null, data: null, rate: 1, poll: null, mutedMic: false };
  const VIDEO = /https?:\/\/(?:[\w-]+\.)*(?:bilibili\.com|b23\.tv|youtube\.com|youtu\.be)\/\S+/i;
  const closedKey = (id) => `listenClosed:${id}`;
  const fmt = (t) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60); return `${m}:${String(Math.floor(t % 60)).padStart(2, "0")}`; };
  const el = (id) => document.getElementById(id);

  // ---------- 面板 ----------
  const panel = h("section", { id: "listen-panel", class: "hidden", "aria-label": "精听" },
    h("div", { class: "lp-head" },
      h("strong", { id: "lp-title" }, "精听"),
      h("a", { id: "lp-video", class: "lp-link", target: "_blank", rel: "noopener" }, "看视频"),
      h("button", { id: "lp-close", type: "button", "aria-label": "关掉进度条" }, "✕")),
    h("div", { id: "lp-wait", class: "lp-wait" }),
    h("div", { id: "lp-body" },
      h("div", { id: "lp-track", class: "lp-track", role: "slider", "aria-label": "整段进度", tabindex: "0" },
        h("i", { id: "lp-played" }), h("b", { id: "lp-knob" })),
      h("div", { id: "lp-zoom", class: "lp-zoom" }),
      h("div", { class: "lp-row" },
        h("span", { id: "lp-time", class: "lp-time" }, "0:00 / 0:00"),
        h("span", { id: "lp-where", class: "lp-time" })),
      h("div", { class: "lp-ctl" },
        h("button", { id: "lp-prev", type: "button" }, "上一句"),
        h("button", { id: "lp-play", type: "button", class: "lp-main", "aria-label": "播放" }, "▶"),
        h("button", { id: "lp-next", type: "button" }, "下一句"),
        h("button", { id: "lp-speed", type: "button" }, "1×"),
        h("button", { id: "lp-stuck", type: "button", class: "lp-stuck" }, "卡住了"))));
  document.body.append(panel);

  function sentenceAt(t) {
    const s = st.data?.sentences || [];
    let k = 0;
    for (let i = 0; i < s.length; i++) if (s[i].s <= t + 0.05) k = i;
    return k;
  }

  // 局部放大：当前位置前后约 40 秒里的句子，按时长排开，点一句跳到句首
  const ZOOM = 40;
  function paintZoom(t) {
    const box = el("lp-zoom");
    const s = st.data.sentences;
    const from = Math.max(0, Math.min(t - ZOOM / 3, st.data.duration - ZOOM));
    const to = from + ZOOM;
    const cur = sentenceAt(t);
    box.replaceChildren(...s.filter((x) => x.e > from && x.s < to).map((x) => {
      const left = Math.max(0, (x.s - from) / ZOOM) * 100;
      const width = Math.max(1.2, (Math.min(x.e, to) - Math.max(x.s, from)) / ZOOM * 100);
      const k = s.indexOf(x);
      const b = h("button", { type: "button", class: `lp-seg${k === cur ? " on" : ""}${x.e < t ? " done" : ""}`,
        style: `left:${left}%;width:${width}%`, title: x.text, "aria-label": `第 ${x.i} 句` }, String(x.i));
      b.addEventListener("click", () => seek(x.s - 0.15, true));
      return b;
    }));
  }

  let lastZoom = -1;
  function tick() {
    if (!st.data) return;
    const t = audio.currentTime || 0;
    const p = Math.min(1, t / (st.data.duration || 1)) * 100;
    el("lp-played").style.width = `${p}%`;
    el("lp-knob").style.left = `${p}%`;
    el("lp-time").textContent = `${fmt(t)} / ${fmt(st.data.duration)}`;
    const k = sentenceAt(t);
    el("lp-where").textContent = `第 ${st.data.sentences[k]?.i ?? 1} / ${st.data.sentences.length} 句`;
    if (Math.abs(t - lastZoom) > 0.4) { lastZoom = t; paintZoom(t); }
  }
  audio.addEventListener("timeupdate", tick);
  audio.addEventListener("play", () => {
    el("lp-play").textContent = "❚❚";
    el("lp-play").setAttribute("aria-label", "暂停");
    // 免按键语音开着时，麦克风会把视频声音当成你在说话：放的时候先关麦，点「卡住了」再打开
    if (typeof hf !== "undefined" && hf.on && !hf.muted) { pauseMic(); st.mutedMic = true; }
  });
  audio.addEventListener("pause", () => { el("lp-play").textContent = "▶"; el("lp-play").setAttribute("aria-label", "播放"); });

  function seek(t, play = false) {
    audio.currentTime = Math.max(0, Math.min(t, st.data?.duration || t));
    lastZoom = -1;
    tick();
    if (play) start();
  }
  function start(interrupt = true) {
    unlockAudio();
    if (interrupt && typeof stopPlayback === "function") stopPlayback();  // 自己点播放：Iris 正在说就先停下
    audio.playbackRate = st.rate;
    audio.play().catch(() => toast("点一下播放键开始"));
  }

  el("lp-play").addEventListener("click", () => (audio.paused ? start() : audio.pause()));
  el("lp-prev").addEventListener("click", () => {
    const s = st.data.sentences, k = sentenceAt(audio.currentTime);
    seek(s[audio.currentTime - s[k].s > 1.2 ? k : Math.max(0, k - 1)].s - 0.15, true);
  });
  el("lp-next").addEventListener("click", () => {
    const s = st.data.sentences;
    seek(s[Math.min(s.length - 1, sentenceAt(audio.currentTime) + 1)].s - 0.15, true);
  });
  el("lp-speed").addEventListener("click", () => {
    const rates = [1, 0.85, 0.7];
    st.rate = rates[(rates.indexOf(st.rate) + 1) % rates.length];
    audio.playbackRate = st.rate;
    el("lp-speed").textContent = `${st.rate}×`;
  });
  // 卡住了：停下，打开麦克风（首页）或者光标放进输入框（打字页），直接说哪里没听出来
  el("lp-stuck").addEventListener("click", async () => {
    audio.pause();
    if (currentPage === "chat") {
      el("text-input")?.focus();
      return toast("停在这里了：打字或按话筒说哪里没听出来", 2500);
    }
    st.mutedMic = false;
    await wakeIris();
    toast("停在这里了：直接说哪里没听出来", 2500);
  });
  const track = el("lp-track");
  const seekFromEvent = (e) => {
    const r = track.getBoundingClientRect();
    seek(((e.clientX - r.left) / r.width) * st.data.duration);
  };
  track.addEventListener("pointerdown", (e) => {
    if (!st.data) return;
    e.stopPropagation();  // 别让首页左右滑动接管
    track.setPointerCapture(e.pointerId);
    seekFromEvent(e);
    const move = (ev) => seekFromEvent(ev);
    track.addEventListener("pointermove", move);
    track.addEventListener("pointerup", () => track.removeEventListener("pointermove", move), { once: true });
  });
  track.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") seek(audio.currentTime + 5);
    if (e.key === "ArrowLeft") seek(audio.currentTime - 5);
  });
  panel.addEventListener("pointerdown", (e) => e.stopPropagation());  // 面板上的手势不算首页滑动
  el("lp-close").addEventListener("click", () => close(true));

  // ---------- 打开 / 关闭 ----------
  function show() {
    panel.classList.remove("hidden");
    place();
  }
  // 首页时贴在屏幕上方；打字页时贴在顶栏下面
  function place() {
    if (!st.id) return;
    const onChat = currentPage === "chat";
    const visible = onChat || currentPage === "home";
    panel.classList.toggle("hidden", !visible);
    panel.classList.toggle("on-chat", onChat);
    document.body.classList.toggle("listening", visible);
  }

  async function open(id, { quiet = false } = {}) {
    if (st.id !== id) {
      audio.pause();
      st.id = id;
      st.data = null;
      lastZoom = -1;
    }
    try { localStorage.removeItem(closedKey(id)); } catch {}
    show();
    await load(quiet);
  }

  async function load(quiet) {
    clearTimeout(st.poll);
    const id = st.id;
    let m;
    try {
      m = await api(`/api/materials/${id}`);
    } catch (err) {
      if (!quiet) toast(err.message, 4000);
      return close(false);
    }
    if (st.id !== id) return;
    el("lp-title").textContent = m.title;
    el("lp-video").href = m.link || "#";
    el("lp-video").hidden = !m.link;
    if (m.status === "failed") {
      el("lp-wait").textContent = m.error || "处理出错了";
      el("lp-wait").hidden = false;
      el("lp-body").hidden = true;
      return;
    }
    if (!m.listen) {  // 还在下载、识别：先去 B 站看无字幕的那段，回来就好了
      const p = m.progress || {};
      el("lp-wait").textContent = p.stage === "识别" && p.total
        ? `正在识别每句话 ${p.done}/${p.total} 分钟…可以先点「看视频」把开头听一遍`
        : "正在下载音频…";
      el("lp-wait").hidden = false;
      el("lp-body").hidden = true;
      st.poll = setTimeout(() => load(true), 2000);
      return;
    }
    if (!st.data) {
      st.data = await api(`/api/materials/${id}/listen`);
      audio.src = st.data.audio_url;
      el("lp-wait").hidden = true;
      el("lp-body").hidden = false;
      tick();
      if (!quiet) toast("进度条好了：听到卡住的地方点「卡住了」", 3000);
    }
  }

  function close(byUser) {
    audio.pause();
    clearTimeout(st.poll);
    if (byUser && st.id) { try { localStorage.setItem(closedKey(st.id), "1"); } catch {} }
    st.id = null;
    st.data = null;
    panel.classList.add("hidden");
    document.body.classList.remove("listening");
  }

  // 打开 app 时：今天最近附上的资料是精听、而且没被关掉，就把进度条接上
  function restore(conv) {
    const last = [...(conv.messages || [])].reverse().find((m) => m.role === "material");
    const mat = last?.material;
    if (!mat?.id || mat.mode !== "listen") return;
    let closed = false;
    try { closed = localStorage.getItem(closedKey(mat.id)) === "1"; } catch {}
    if (!closed) open(mat.id, { quiet: true });
  }

  // 输入框里贴了视频链接：建一份精听资料，附到今天的对话里，进度条先浮出来显示进度
  async function fromText(text) {
    const m = text.match(VIDEO);
    if (!m) return false;
    try {
      toast("收到链接，正在下载音频…", 3000);
      const mat = await api("/api/materials/link", jsonBody("POST", { url: m[0] }));
      await useMaterial(mat.id, mat.title, "listen");
      await open(mat.id);
    } catch (err) {
      toast(err.message, 5000);
    }
    return true;
  }

  return {
    open, close, restore, fromText, place,
    active: () => !!st.data,
    id: () => st.id,
    // 发给 Iris 的播放位置：只有进度条在用时才发
    pos: () => (st.data ? audio.currentTime : null),
    audioUrl: () => st.data?.audio_url,
    // Iris 说"继续"：从停下的地方接着放
    resume: () => { if (st.data) start(false); },
  };
})();
window.Listen = Listen;
