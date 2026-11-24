// 精听：首页上贴一个视频链接 → 服务器下载音频、识别出每句话 → 首页上方浮出视频窗和按句分段的进度条。
// 播放只放音频，不接通通话（通话按时长计费，外放的声音也会被麦克风当成你在说话）。
// 卡住了点「卡住了」：停在这一句、接通 Iris，直接说哪里没听出来；她回答里直接放原声片段，
// 说"继续"接着放，说"听完了"她回顾一下你卡住的地方再收起。
// 视频窗是 B 站自己的播放器：我们读不到它播到哪，进度条是另一个播放器（我们下载的音频），两者不同步。
// 依赖 app.js 里的全局函数：h、api、jsonBody、toast、useMaterial、currentPage、state、hf、wakeIris、unmuteMic、
// stopPlayback、unlockAudio。

const Listen = (() => {
  const audio = new Audio();  // 资料本身：停下的位置就是"卡住的地方"
  audio.preload = "auto";
  const st = { id: null, data: null, rate: 1, poll: null, link: "", mini: false, lastId: null, generation: 0 };
  const VIDEO = /https?:\/\/(?:[\w-]+\.)*(?:bilibili\.com|b23\.tv|youtube\.com|youtu\.be)\/\S+/i;
  const learningKey = (kind, id) => {
    const legacy = `${kind}:${id}`;
    if (!state.status.accounts) return legacy;
    const account = state.status.account_id;
    if (!account) throw new Error('请先登录');
    const key = `${kind}:${account}:${id}`;
    // Existing device progress belongs exclusively to the reserved original owner.
    if (account === 'owner') {
      try {
        const previous = localStorage.getItem(legacy);
        if (previous !== null) {
          if (localStorage.getItem(key) === null) localStorage.setItem(key, previous);
          localStorage.removeItem(legacy);
        }
      } catch {}
    }
    return key;
  };
  const closedKey = id => learningKey('listenClosed', id);
  const posKey = id => learningKey('listenPos', id);
  const fmt = (t) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60); return `${m}:${String(Math.floor(t % 60)).padStart(2, "0")}`; };
  const el = (id) => document.getElementById(id);

  // ---------- 面板 ----------
  const panel = h("section", { id: "listen-panel", class: "hidden", "aria-label": "精听" },
    h("div", { class: "lp-head" },
      h("button", { id: "lp-go", type: "button", "aria-label": "展开接着听" }, "▶"),
      h("strong", { id: "lp-title" }, "精听"),
      h("span", { id: "lp-mini-time", class: "lp-time" }),
      h("button", { id: "lp-sync", type: "button", hidden: "" }, "画面跟到这句"),
      h("button", { id: "lp-fold", type: "button", "aria-label": "收起或展开视频" }, "视频 ▾"),
      h("button", { id: "lp-min", type: "button", "aria-label": "收起成一条" }, "▴"),
      h("button", { id: "lp-close", type: "button", "aria-label": "关掉精听" }, "✕")),
    h("div", { id: "lp-player", class: "lp-player", hidden: "" }),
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
  document.getElementById("home").append(panel);
  // 视频窗多高（展开 / 收成一条 / 折叠视频），首页对话流的顶边就退到它下面
  new ResizeObserver(() => {
    const home = document.getElementById("home");
    if (panel.offsetHeight) home.style.setProperty("--lp-bottom", `${Math.round(panel.offsetTop + panel.offsetHeight)}px`);
  }).observe(panel);

  // B 站、YouTube 自己的嵌入播放器。at：从第几秒开始放（"画面跟到这句"），不给就停在开头不自动放
  function embedUrl(link, at = null) {
    const t = at == null ? "" : Math.max(0, Math.floor(at));
    const bv = link.match(/BV[0-9A-Za-z]{10}/);
    if (bv) {
      const p = link.match(/[?&]p=(\d+)/);
      return `https://player.bilibili.com/player.html?bvid=${bv[0]}&p=${p ? p[1] : 1}&danmaku=0&high_quality=1`
        + (t === "" ? "&autoplay=0" : `&autoplay=1&t=${t}`);
    }
    const yt = link.match(/(?:youtu\.be\/|[?&]v=)([\w-]{11})/);
    return yt ? `https://www.youtube.com/embed/${yt[1]}` + (t === "" ? "" : `?autoplay=1&start=${t}`) : null;
  }
  function showPlayer(link) {
    const box = el("lp-player");
    const src = link && embedUrl(link);
    if (!src) { box.replaceChildren(); box.hidden = true; el("lp-fold").hidden = true; return; }
    if (box.firstChild?.src !== src) {
      box.replaceChildren(h("iframe", { src, title: "视频", allow: "autoplay; fullscreen; encrypted-media", allowfullscreen: "",
        referrerpolicy: "no-referrer-when-downgrade" }));
    }
    let folded = false;
    try { folded = localStorage.getItem("listenVideoFolded") === "1"; } catch {}
    box.hidden = folded;
    el("lp-fold").hidden = false;
    el("lp-sync").hidden = !st.data;
    el("lp-fold").textContent = folded ? "视频 ▸" : "视频 ▾";
  }
  // 画面跟到这句：B 站播放器读不到、也控制不了，只能让它从这句的秒数重新开始放；进度条先停下，免得两边一起出声
  el("lp-sync").addEventListener("click", () => {
    if (!st.data || !st.link) return;
    const s = st.data.sentences[sentenceAt(audio.currentTime)];
    audio.pause();
    stopPlayback();
    const box = el("lp-player");
    box.hidden = false;
    el("lp-fold").textContent = "视频 ▾";
    box.replaceChildren(h("iframe", { src: embedUrl(st.link, s.s - 0.5), title: "视频", allow: "autoplay; fullscreen; encrypted-media",
      allowfullscreen: "", referrerpolicy: "no-referrer-when-downgrade" }));
    toast("视频跳到这一句了。要问问题，回到下面的进度条再问", 3000);
  });
  el("lp-fold").addEventListener("click", () => {
    const box = el("lp-player");
    box.hidden = !box.hidden;
    el("lp-fold").textContent = box.hidden ? "视频 ▸" : "视频 ▾";
    try { localStorage.setItem("listenVideoFolded", box.hidden ? "1" : ""); } catch {}
  });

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
    el("lp-mini-time").textContent = fmt(t);
    savePos(t);
    const k = sentenceAt(t);
    el("lp-where").textContent = `第 ${st.data.sentences[k]?.i ?? 1} / ${st.data.sentences.length} 句`;
    if (Math.abs(t - lastZoom) > 0.4) { lastZoom = t; paintZoom(t); }
  }
  audio.addEventListener("timeupdate", tick);
  audio.addEventListener("play", () => { el("lp-play").textContent = "❚❚"; el("lp-play").setAttribute("aria-label", "暂停"); });
  audio.addEventListener("pause", () => { el("lp-play").textContent = "▶"; el("lp-play").setAttribute("aria-label", "播放"); });

  let savedAt = 0;
  function savePos(t, now = false) {
    if (!st.id || (!now && Date.now() - savedAt < 4000)) return;
    savedAt = Date.now();
    try { localStorage.setItem(posKey(st.id), String(Math.round(t * 10) / 10)); } catch {}
  }
  audio.addEventListener("pause", () => savePos(audio.currentTime, true));

  function seek(t, play = false) {
    audio.currentTime = Math.max(0, Math.min(t, st.data?.duration || t));
    lastZoom = -1;
    tick();
    if (play) start();
  }
  // 开始放：只放音频。已经在和 Iris 通话就不断，开口照样能问（听的时候开口要更响一点才算插话，见 app.js 的 hfFrame）
  function start(interrupt = true) {
    unlockAudio();
    if (interrupt) stopPlayback();  // 自己点播放：Iris 正在说就先停下
    if (state.awake && hf.on && hf.muted) unmuteMic();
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
  // 卡住了（开口打断不灵时的兜底）：停下，Iris 开始听，直接说哪里没听出来
  el("lp-stuck").addEventListener("click", async () => {
    audio.pause();
    stopPlayback();
    if (!state.awake) await wakeIris();
    else if (hf.on && hf.muted) unmuteMic();
    toast("停在这里了：直接说哪里没听出来", 2500);
  });
  const track = el("lp-track");
  const seekFromEvent = (e) => {
    const r = track.getBoundingClientRect();
    seek(((e.clientX - r.left) / r.width) * st.data.duration);
  };
  let seekPointer = null;
  track.addEventListener("pointerdown", e => {
    if (!st.data || !e.isPrimary || e.button !== 0 || seekPointer != null) return;
    e.stopPropagation();
    seekPointer = e.pointerId;
    track.setPointerCapture(e.pointerId);
    seekFromEvent(e);
  });
  track.addEventListener("pointermove", e => {
    if (e.pointerId === seekPointer && st.data) seekFromEvent(e);
  });
  function endSeek(e) {
    if (e.pointerId !== seekPointer) return;
    seekPointer = null;
    if (track.hasPointerCapture(e.pointerId)) track.releasePointerCapture(e.pointerId);
  }
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) track.addEventListener(type,endSeek);
  track.addEventListener("keydown", (e) => {
    if (e.key === "ArrowRight") seek(audio.currentTime + 5);
    if (e.key === "ArrowLeft") seek(audio.currentTime - 5);
  });
  panel.addEventListener("pointerdown", (e) => e.stopPropagation());  // 面板上的手势不算首页滑动
  panel.addEventListener("click", (e) => e.stopPropagation());        // 也不算双击唤醒 / 睡觉
  el("lp-close").addEventListener("click", () => close(true));

  // ---------- 打开 / 收起 / 关闭 ----------
  // 只在首页显示（今天页是只读记录）。收起（mini）：缩成顶部一条，标题 + 听到哪，点一下展开接着听
  function place() {
    const visible = !!st.id && currentPage === "home";
    panel.classList.toggle("hidden", !visible);
    panel.classList.toggle("mini", st.mini);
    document.body.classList.toggle("listening", visible && !st.mini);
    document.getElementById("home").classList.toggle("with-listen", visible);
  }

  async function open(id, { quiet = false, mini = false } = {}) {
    if (st.id !== id) {
      st.generation++;
      seekPointer = null;
      audio.pause();
      st.id = id;
      st.data = null;
      st.link = "";
      lastZoom = -1;
    }
    st.lastId = id;
    st.mini = mini;
    try { localStorage.removeItem(closedKey(id)); } catch {}
    place();
    await load(quiet);
  }
  // 先不听了：缩成一条，停下，进度留着
  function collapse() {
    if (!st.id) return;
    audio.pause();
    st.mini = true;
    place();
  }
  function expand(play = false) {
    if (!st.id) return;
    st.mini = false;
    place();
    if (play && st.data) start();
  }
  // Iris 说“打开视频”：给了编号就开那一份；没给就展开收起着的，或者今天最近听的那个
  async function reopen(id = null) {
    id = id || st.id || st.lastId;
    if (!id) return toast("没找到要打开的视频", 2500);
    if (id === st.id) return expand();
    await open(id);
  }
  el("lp-min").addEventListener("click", collapse);
  el("lp-go").addEventListener("click", () => expand(true));
  el("lp-title").addEventListener("click", () => st.mini && expand());

  async function load(quiet) {
    clearTimeout(st.poll);
    const id = st.id, generation = st.generation;
    const current = () => st.id === id && st.generation === generation;
    let m;
    try {
      m = await api(`/api/materials/${id}`);
    } catch (err) {
      if (!current()) return;
      if (!quiet) toast(err.message, 4000);
      return close(false);
    }
    if (!current()) return;
    el("lp-title").textContent = m.title;
    if (m.link !== st.link) { st.link = m.link; showPlayer(m.link); }  // 下载完会换成真正的视频地址（短链接展开后）
    if (m.status === "failed") {
      el("lp-wait").textContent = m.error || "处理出错了";
      el("lp-wait").hidden = false;
      el("lp-body").hidden = true;
      return;
    }
    if (!m.listen) {  // 还在下载、识别：先在上面的视频窗里看无字幕的那段，回来就好了
      const p = m.progress || {};
      el("lp-wait").textContent = p.stage === "识别" && p.total
        ? `正在识别每句话 ${p.done}/${p.total} 分钟…可以先看一遍无字幕的视频`
        : "正在下载音频…";
      el("lp-wait").hidden = false;
      el("lp-body").hidden = true;
      st.poll = setTimeout(() => load(true), 2000);
      return;
    }
    if (!st.data) {
      let data;
      try { data = await api(`/api/materials/${id}/listen`); }
      catch (err) {
        if (!current()) return;
        el("lp-wait").textContent = err.message;
        el("lp-wait").hidden = false;
        el("lp-body").hidden = true;
        if (!quiet) toast(err.message,4000);
        return;
      }
      if (!current()) return;
      st.data = data;
      audio.src = st.data.audio_url;
      let at = 0;
      try { at = Number(localStorage.getItem(posKey(id))) || 0; } catch {}
      if (at > 0) audio.currentTime = Math.min(at, st.data.duration - 1); // 上次听到哪
      el("lp-wait").hidden = true;
      el("lp-body").hidden = false;
      el("lp-sync").hidden = el("lp-fold").hidden;  // 有视频窗时才有"画面跟到这句"
      tick();
      if (!quiet) toast("进度条好了：听到卡住直接开口，或点「卡住了」", 3000);
    }
  }

  function close(byUser) {
    st.generation++;
    seekPointer = null;
    audio.pause();
    clearTimeout(st.poll);
    if (byUser && st.id) { try { localStorage.setItem(closedKey(st.id), "1"); } catch {} }
    st.id = null;
    st.data = null;
    st.link = "";
    st.mini = false;
    el("lp-player").replaceChildren();  // 视频也停掉
    place();
  }

  // 打开 app 时：今天最近附上的精听没听完（没点 ✕、没说听完了），就收成一条细条提醒你，点一下接着听
  function restore(conv) {
    const last = [...(conv.messages || [])].reverse().find((m) => m.role === "material" && m.material?.mode === "listen");
    const mat = last?.material;
    if (!mat?.id) return;
    st.lastId = mat.id;
    let closed = false;
    try { closed = localStorage.getItem(closedKey(mat.id)) === "1"; } catch {}
    if (!closed && st.id !== mat.id) open(mat.id, { quiet: true, mini: true });
  }

  // 贴了视频链接：建一份精听资料，附到今天的对话里，视频窗和进度条先浮出来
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
    open, close, restore, fromText, place, collapse, expand, reopen,
    active: () => !!st.data && !st.mini,
    id: () => st.id,
    // 发给 Iris 的播放位置：只有进度条展开着在用时才发
    pos: () => (st.data && !st.mini ? audio.currentTime : null),
    // 视频窗的状态：open:资料号 展开 | mini:资料号 收起成细条 | null 关了
    state: () => (st.id ? `${st.mini ? "mini" : "open"}:${st.id}` : null),
    audioUrl: () => st.data?.audio_url,
    playing: () => !!st.data && !audio.paused,
    audible: () => !!st.data && !audio.paused && !audio.ended && audio.readyState >= 3,
    pause: () => audio.pause(),
    // Iris 说"继续"：从停下的地方接着放
    resume: () => { if (st.data) start(false); },
  };
})();
window.Listen = Listen;
