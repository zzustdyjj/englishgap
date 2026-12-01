// 听力板块（独立试验，先不接 GAP 库）：按句精听。
// 列表：「资料」里有原声、切好句子的音频 / 视频。详情：原文默认遮住，按句播放。
// 正在放的这句：点一个词＝掀开它，滑过一串＝掀开一串（记进热度）；掀开的词再点＝选中，
// 选中的词出现在底部提问栏，用快捷问题（什么意思 / 怎么连读 / 怎么读）或者自己打字问 Iris，回答批注在这句下面。
// 依赖 app.js 的 h / $ / api / jsonBody / toast / setTopbar / presentSubpage / rememberParentScroll / PAGES / currentPage。

const ListenLab = (() => {
  const audio = new Audio();
  audio.preload = "auto";
  const st = {
    list: null, id: null, m: null, S: [], data: {}, k: 0, rate: 1, mode: "cont", reveal: false,
    sel: null,         // 选中的词：{ i, js: Set }，只在一句里
    showQa: new Set(), // 手动展开了问答的句子
    jumpK: -1,         // 最近一次是点了哪句开始放的（「没懂」判断是哪句用）
    drag: null,
    tab: "listen", askAll: false, pending: new Set(), stopAt: null, seq: 0, saveTimer: null,
  };
  // marks[i] = { 词序号: "peek"（掀开看了）| "focus"（点出来确实不会的） }；marks[i] 存在＝这句卡过
  const KEY_SAVE = ["marks", "marks1", "heat", "heat2", "pass", "stuck2", "pos"];
  const fmt = (t) => { t = Math.max(0, t || 0); return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`; };
  const root = () => $("#ll-root");
  const D = () => st.data;
  const marksOf = (i) => (D().marks || {})[i];
  const pass = () => D().pass || 1;
  const kOf = (i) => st.S.findIndex((s) => s.i === i);
  const clean = (w) => w.replace(/^["“‘(]+|[.,!?;:"”’)]+$/g, "");

  // ---------- 保存（标记、热度、位置；问答由服务器存） ----------
  function save(now = false) {
    clearTimeout(st.saveTimer);
    const id = st.id;
    const run = () => {
      if (id == null) return;
      const body = {};
      for (const k of KEY_SAVE) if (k in D()) body[k] = D()[k];
      api(`/api/listen-lab/${id}/state`, jsonBody("PUT", body)).catch(() => {});
    };
    if (now) run(); else st.saveTimer = setTimeout(run, 800);
  }
  function bump(i, n = 1) {
    if (n <= 0) return;
    const key = pass() === 2 ? "heat2" : "heat";
    const heat = (D()[key] ||= {});
    heat[i] = (heat[i] || 0) + n;
    save();
    drawHeat();
  }

  // ---------- 播放 ----------
  const idxAt = (t) => {
    let lo = 0, hi = st.S.length - 1, ans = 0;
    while (lo <= hi) { const mid = (lo + hi) >> 1; if (st.S[mid].s <= t + 0.02) { ans = mid; lo = mid + 1; } else hi = mid - 1; }
    return ans;
  };
  let raf = 0;
  function tick() {
    raf = 0;
    if (st.id == null) return;
    const t = audio.currentTime;
    if (st.stopAt != null && t >= st.stopAt) {
      audio.pause();
      st.stopAt = null;
      st.onStop?.();
    }
    // 放切片（词、慢放）时不换「当前句」
    if (!st.clip && st.lock == null) {
      const k = idxAt(t);
      if (k !== st.k) setK(k);
    }
    curWord(t);
    drawHead();
    if (!audio.paused) raf = requestAnimationFrame(tick);
  }
  audio.addEventListener("play", () => { if (!raf) raf = requestAnimationFrame(tick); syncPlay(); });
  audio.addEventListener("pause", () => { syncPlay(); if (st.id != null) { D().pos = audio.currentTime; save(); } });
  audio.addEventListener("ended", () => { st.stopAt = null; syncPlay(); });

  // 跑火车：正在读的那个词加深一点
  let curEl = null;
  function curWord(t) {
    const s = st.S[st.k];
    let j = -1;
    if (s && st.tab === "listen" && t >= s.s - 0.05 && t <= s.e + 0.2) for (let n = 0; n < s.w.length && s.w[n][0] <= t + 0.03; n++) j = n;
    const el = j >= 0 ? document.querySelector(`#ll-s-${s.i} .ll-w[data-j="${j}"]`) : null;
    if (el === curEl && el?.classList.contains("cur")) return;
    curEl?.classList.remove("cur");
    el?.classList.add("cur");
    curEl = el;
  }

  // 播放一段：[from, to)；to 为空就一直往下放（连续模式）。clip＝只是放个片段，不换当前句
  function playRange(from, to, rate = st.rate, clip = false) {
    st.seq++;
    st.onStop = null;
    st.clip = clip;
    st.lock = null;
    audio.playbackRate = rate;
    audio.currentTime = Math.max(0, from);
    st.stopAt = to;
    return audio.play().catch(() => {});
  }
  function playAndWait(from, to, rate, clip = true) {
    return new Promise((resolve) => {
      playRange(from, to, rate, clip);
      const seq = st.seq;
      st.onStop = () => resolve(seq === st.seq);
    });
  }
  const sentEnd = (k) => (st.mode === "stop" ? st.S[k].e + 0.15 : null);
  // 点一句（或上一句 / 下一句 / 重听）：只放这一句，放完停下；想往下接着听按 ▶
  function playSentence(k) {
    k = Math.max(0, Math.min(st.S.length - 1, k));
    if (st.sel && st.sel.i !== st.S[k].i) clearSel();
    st.jumpK = k;
    playRange(st.S[k].s - 0.05, st.S[k].e + 0.15);
    st.lock = k;  // 停在句尾时可能已经越过下一句的开头，当前句不跟着变
    setK(k, true);
  }
  // ▶：连续模式从停下的地方往下一直放；逐句模式放完这句（这句放完了就放下一句）
  function togglePlay() {
    if (!audio.paused) { audio.pause(); return; }
    const k = st.k, s = st.S[k], nx = st.S[k + 1];
    const t = audio.currentTime;
    const ended = t >= s.e - 0.1;
    if (st.mode === "stop") {
      if (ended && nx) return playSentence(k + 1);
      playRange(t < s.s - 0.3 || ended ? s.s - 0.05 : t, s.e + 0.15);
      st.lock = k;
    } else {
      const from = t < s.s - 0.3 || t > s.e + 0.6 ? s.s - 0.05 : ended && nx ? Math.min(t, nx.s - 0.05) : t;
      playRange(from, null);
    }
  }
  function prev() {
    const k = st.k;
    const t = audio.currentTime;
    playSentence(t - st.S[k].s > 1.2 && t < st.S[k].e ? k : k - 1);
  }
  const next = () => playSentence(st.k + 1);
  const replay = () => playSentence(st.k);

  // ---------- 列表 ----------
  async function loadList() {
    st.id = null;
    audio.pause();
    const box = root();
    box.replaceChildren(h("div", { class: "muted ll-loading" }, "加载中…"));
    let list;
    try { list = await api("/api/listen-lab"); } catch (err) { box.replaceChildren(h("div", { class: "empty" }, err.message)); return; }
    if (currentPage !== "listen" || st.id != null) return;
    st.list = list;
    box.replaceChildren(
      h("p", { class: "muted ll-intro" }, "按句精听：原文先遮住。正在放的那句，哪个词没听出来就点它（或者滑过一串）掀开；掀开的词再点一下选中，问 Iris。音频、视频在「资料」里上传。"),
      list.length ? h("ul", { class: "ll-list" }, ...list.map((m) => h("li", { class: "ll-item", onclick: () => open(m.id) },
        h("div", { class: "ll-item-title" }, m.title),
        h("div", { class: "muted ll-item-meta" }, [fmt(m.duration), `${m.sentences} 句`,
          m.pos > 1 ? `听到 ${fmt(m.pos)}` : null, m.stuck ? `卡住 ${m.stuck} 句` : null, m.pass === 2 ? "第二遍" : null].filter(Boolean).join(" · ")))))
        : h("div", { class: "empty" }, "还没有可以精听的音频。去「资料」上传音频或视频，处理好以后会出现在这里。",
          h("div", {}, h("button", { type: "button", class: "primary ll-go-mat", onclick: () => showPage("materials") }, "去资料上传"))));
  }

  // ---------- 详情 ----------
  async function open(id) {
    rememberParentScroll();
    st.id = id;
    root().replaceChildren(h("div", { class: "muted ll-loading" }, "加载中…"));
    let m;
    try { m = await api(`/api/listen-lab/${id}`); }
    catch (err) { toast(err.message); st.id = null; return loadList(); }
    if (st.id !== id || currentPage !== "listen") return;
    st.m = m; st.S = m.sentences; st.data = m.state || {};
    // 旧版标记（miss / unknown）：都当成掀开看过
    for (const mk of Object.values(D().marks || {})) for (const j in mk) if (mk[j] === "miss" || mk[j] === "unknown") mk[j] = mk[j] === "unknown" ? "focus" : "peek";
    st.sel = null; st.showQa = new Set(); st.askAll = false; st.tab = "listen"; st.reveal = false; st.jumpK = -1;
    audio.src = m.audio_url;
    audio.playbackRate = st.rate;
    const pos = D().pos || 0;
    st.k = idxAt(pos);
    audio.addEventListener("loadedmetadata", () => { if (st.id === id) audio.currentTime = st.S[st.k]?.s || 0; }, { once: true });
    setTopbar();
    render();
    presentSubpage();
    if (pos > 1) toast(`从第 ${st.S[st.k].i} 句（${fmt(st.S[st.k].s)}）接着听`);
  }

  function close() {
    audio.pause();
    save(true);
    st.id = null; st.m = null; st.sel = null;
    setTopbar();
    loadList();
    return true;
  }

  function render() {
    const m = st.m;
    root().replaceChildren(
      h("div", { class: "ll-player" }, h("div", { class: "ll-card" },
        h("div", { class: "ll-heat", id: "ll-heat", onclick: (e) => seekHeat(e) }, h("i", { class: "ll-head", id: "ll-head" })),
        h("div", { class: "ll-times" }, h("span", { id: "ll-time" }, "0:00"), h("span", {}, fmt(m.duration))),
        h("div", { class: "ll-ctrl" },
          h("button", { type: "button", class: "ll-btn", onclick: prev, "aria-label": "上一句" }, "⏮", h("small", {}, "上一句")),
          h("button", { type: "button", class: "ll-btn", onclick: replay, "aria-label": "重听这句" }, "↺", h("small", {}, "重听")),
          h("button", { type: "button", class: "ll-btn ll-play", id: "ll-play", onclick: togglePlay, "aria-label": "播放" }, "▶"),
          h("button", { type: "button", class: "ll-btn", onclick: next, "aria-label": "下一句" }, "⏭", h("small", {}, "下一句")),
          h("button", { type: "button", class: "ll-btn ll-stuck", onclick: () => stuck(), "aria-label": "没懂" }, "?", h("small", {}, pass() === 2 ? "还卡" : "没懂"))),
        h("div", { class: "ll-tabs" },
          h("button", { type: "button", class: `ll-tab ${st.tab === "listen" ? "on" : ""}`, onclick: () => setTab("listen") }, "逐句"),
          h("button", { type: "button", class: `ll-tab ${st.tab === "stuck" ? "on" : ""}`, onclick: () => setTab("stuck") }, `卡点 ${stuckList().length || ""}`),
          h("span", { class: "ll-gap" }),
          h("button", { type: "button", class: "ll-chip", id: "ll-rate", onclick: cycleRate }, `${st.rate}x`),
          h("button", { type: "button", class: "ll-chip", id: "ll-mode", onclick: toggleMode, title: "逐句：每句放完停下" }, st.mode === "stop" ? "逐句停" : "连续"),
          h("button", { type: "button", class: `ll-chip ${st.reveal ? "on" : ""}`, id: "ll-reveal", onclick: toggleReveal }, "原文"),
          h("button", { type: "button", class: `ll-chip ${pass() === 2 ? "p2" : ""}`, onclick: passMenu }, pass() === 2 ? "第二遍 ▾" : "听完了 ▾")))),
      h("div", { id: "ll-body" }),
      askBar());
    renderBody();
    drawHeat();
    syncPlay();
  }

  function renderBody() {
    const body = $("#ll-body");
    if (!body) return;
    if (st.tab === "stuck") return body.replaceChildren(renderStuck());
    const general = (D().qa || []).filter((x) => x.i == null);
    body.replaceChildren(
      general.length || st.pending.has("all") ? h("div", { class: "ll-general" }, h("div", { class: "muted" }, "关于整段"), ...qaNodes(general, "all")) : "",
      h("ol", { class: "ll-sents", id: "ll-sents" }, ...st.S.map((s, k) => sentRow(s, k))));
    markCurrent(true);
  }

  // 只有当前句能掀词、选词；别的句子点哪儿都是「跳过去放这一句」
  const live = (k) => k === st.k;

  function sentRow(s, k) {
    const i = s.i, marks = marksOf(i), on = live(k);
    const sel = st.sel?.i === i ? st.sel.js : null;
    const words = s.w.map((w, j) => {
      const tag = marks?.[j];
      const shown = st.reveal || tag;
      return h("span", { class: `ll-w ${shown ? "" : "mask"} ${tag ? `m-${tag}` : ""} ${sel?.has(j) ? "sel" : ""}`, "data-j": j,
        role: on ? "button" : null, onclick: on ? (e) => { e.stopPropagation(); tapWord(i, j); } : null }, w[2]);
    });
    const qa = (D().qa || []).filter((x) => x.i === i);
    const stuck2 = (D().stuck2 || []).includes(i);
    const showQa = k === st.k || st.showQa.has(i) || st.pending.has(i);
    return h("li", { class: `ll-s ${on ? "live" : ""}`, id: `ll-s-${i}`, "data-k": k, "data-tap": on ? null : "1", onclick: on ? null : () => playSentence(k) },
      // 句号：随时点＝从头放这一句。当前句的正文用来掀词、选词；别的句子点正文也是跳过去放
      h("button", { type: "button", class: `ll-no ${stuck2 ? "b2" : ""}`, "aria-label": `播放第 ${i} 句`, onclick: (e) => { e.stopPropagation(); playSentence(k); } }, i),
      h("div", { class: "ll-main" },
        h("div", { class: `ll-text ${on ? "live" : ""}`, onpointerdown: on ? (e) => dragStart(e, i) : null },
          ...words.flatMap((w, j) => (j ? [" ", w] : [w]))),
        qa.length ? h("button", { type: "button", class: "ll-qa-tog", onclick: (e) => { e.stopPropagation(); toggleQa(i); } }, `问过 ${qa.length} ${showQa ? "▴" : "▾"}`) : null,
        showQa && (qa.length || st.pending.has(i)) ? h("div", { class: "ll-qas", onclick: (e) => e.stopPropagation() }, ...qaNodes(qa, i, s)) : null));
  }
  function toggleQa(i) {
    if (st.showQa.has(i)) st.showQa.delete(i); else st.showQa.add(i);
    renderRow(i);
  }

  function qaNodes(list, key, s) {
    const out = list.map((x) => h("div", { class: "ll-qa" },
      h("div", { class: "ll-q" }, x.w?.length && s && !x.q.includes(phrase(s, x.w)) ? h("b", {}, `「${phrase(s, x.w)}」`) : null, x.q),
      h("div", { class: "ll-a" }, ...renderMarkdown(x.a))));
    if (st.pending.has(key)) out.push(h("div", { class: "ll-qa" }, h("div", { class: "ll-a muted" }, "Iris 在听这句…")));
    return out;
  }

  function renderRow(i) {
    const old = $(`#ll-s-${i}`);
    const k = kOf(i);
    if (!old || k < 0) return;
    // 手指正按在这一行上：等抬手再重画，不然这次点按会落空
    if (window.TapControl?.deferRender(old, () => renderRow(i))) return;
    old.replaceWith(sentRow(st.S[k], k));
    if (k === st.k) $(`#ll-s-${i}`)?.classList.add("now");
  }

  // ---------- 掀词、选词 ----------
  function setMark(i, j, v) {
    const marks = ((D().marks ||= {})[i] ||= {});
    if (v) marks[j] = v; else delete marks[j];
  }
  // 问过的词（标「不会」的记号留着）；没问过的，取消选中就退回「掀开过」
  const askedIn = (i) => new Set((D().qa || []).filter((x) => x.i === i).flatMap((x) => x.w || []));
  function setSel(i, js) {
    const old = st.sel;
    if (old) {
      const keep = askedIn(old.i);
      for (const j of old.js) if (!(old.i === i && js.includes(j)) && !keep.has(j) && marksOf(old.i)?.[j] === "focus") setMark(old.i, j, "peek");
    }
    st.sel = js.length ? { i, js: new Set(js) } : null;
    for (const j of js) setMark(i, j, "focus");
    st.askAll = false;
    save();
    if (old && old.i !== i) renderRow(old.i);
    if (i != null) renderRow(i);
    syncAsk();
  }
  // 点一个词：遮着＝掀开。掀开了：点别的词＝重新选这一个；紧挨着已选的＝接上去；只选了它再点＝取消
  function tapWord(i, j) {
    const tag = marksOf(i)?.[j];
    if (!tag && !st.reveal) {
      setMark(i, j, "peek");
      bump(i, 1);
      save();
      renderRow(i);
      return;
    }
    const cur = st.sel?.i === i ? [...st.sel.js].sort((a, b) => a - b) : [];
    if (cur.length === 1 && cur[0] === j) return setSel(i, []);
    if (cur.length && !cur.includes(j) && (j === cur[0] - 1 || j === cur[cur.length - 1] + 1)) return setSel(i, [...cur, j]);
    setSel(i, [j]);
  }
  function clearSel() { if (st.sel) setSel(st.sel.i, []); }

  // 滑过一串：从遮着的词开始滑＝掀开一串；从掀开的词开始滑＝重新选中这一串
  function dragStart(e, i) {
    const w = e.target.closest?.(".ll-w");
    if (!w || !e.isPrimary || e.button !== 0) return;
    const j = Number(w.dataset.j);
    const tag = marksOf(i)?.[j];
    st.drag = { i, from: j, to: j, x: e.clientX, y: e.clientY, moved: false, id: e.pointerId,
      mode: tag || st.reveal ? "sel" : "reveal", row: e.currentTarget };
    addEventListener("pointermove", dragMove, true);
    addEventListener("pointerup", dragEnd, true);
    addEventListener("pointercancel", dragEnd, true);
  }
  // 滑过的范围；选词时只到掀开的词为止（遮着的词不能被选中，碰到就停）
  function dragRange(d) {
    let lo = Math.min(d.from, d.to), hi = Math.max(d.from, d.to);
    if (d.mode === "sel" && !st.reveal) {
      const open = (j) => !!marksOf(d.i)?.[j];
      if (d.to >= d.from) { hi = d.from; while (hi < d.to && open(hi + 1)) hi++; lo = d.from; }
      else { lo = d.from; while (lo > d.to && open(lo - 1)) lo--; hi = d.from; }
    }
    return [lo, hi];
  }
  function dragMove(e) {
    const d = st.drag;
    if (!d || e.pointerId !== d.id) return;
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 10) return;
    if (!d.moved) { d.moved = true; window.TapControl?.claim(d.id); }
    e.preventDefault();
    const el = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".ll-w");
    if (!el || !d.row.contains(el)) return;
    d.to = Number(el.dataset.j);
    const [lo, hi] = dragRange(d);
    d.row.querySelectorAll(".ll-w").forEach((x) => {
      const j = Number(x.dataset.j);
      x.classList.toggle(d.mode === "reveal" ? "peeking" : "selecting", j >= lo && j <= hi);
    });
  }
  function dragEnd(e) {
    const d = st.drag;
    if (!d || e.pointerId !== d.id) return;
    removeEventListener("pointermove", dragMove, true);
    removeEventListener("pointerup", dragEnd, true);
    removeEventListener("pointercancel", dragEnd, true);
    st.drag = null;
    if (!d.moved) return;  // 只是点了一下：交给词自己的点按
    const [lo, hi] = dragRange(d);
    const js = Array.from({ length: hi - lo + 1 }, (_, n) => lo + n);
    if (d.mode === "reveal") {
      let added = 0;
      for (const j of js) if (!marksOf(d.i)?.[j]) { setMark(d.i, j, "peek"); added++; }
      bump(d.i, added);
      save();
      renderRow(d.i);
    } else setSel(d.i, js);
    if (st.pendingK != null) { const k = st.pendingK; st.pendingK = null; setK(k); }
  }

  // 选中的词：按原文顺序，中间断开的用 … 连
  function phrase(s, js) {
    const list = [...js].sort((a, b) => a - b);
    return list.map((j, n) => (n && j !== list[n - 1] + 1 ? "… " : "") + clean(s.w[j][2])).join(" ").replace(/ … /g, " … ");
  }
  // 选中的词连成的原声片段（从第一个到最后一个）
  function playSel(rate) {
    if (!st.sel) return;
    const s = st.S[kOf(st.sel.i)], js = [...st.sel.js];
    const a = s.w[Math.min(...js)], b = s.w[Math.max(...js)];
    return playAndWait(a[0] - 0.12, b[1] + 0.12, rate);
  }

  // ---------- 没懂：停下，这句记一笔，提示掀词 ----------
  function stuck() {
    const playing = !audio.paused;
    audio.pause();
    st.seq++;
    let k = st.k;
    // 连续放的时候刚进下一句半秒内按的，多半说的是上一句
    if (playing && k > 0 && k !== st.jumpK && audio.currentTime - st.S[k].s < 0.5) setK(k - 1);
    k = st.k;
    const i = st.S[k].i;
    if (st.tab !== "listen") setTab("listen");
    const marks = (D().marks ||= {});
    if (marks[i] == null) marks[i] = {};
    if (pass() === 2) { const s2 = (D().stuck2 ||= []); if (!s2.includes(i)) s2.push(i); }
    bump(i, 2);
    renderRow(i);
    $(`#ll-s-${i}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
    toast("点没听出的词掀开它，或者手指滑过一串");
  }

  // ---------- 打字问 Iris ----------
  const QUICK = [
    { label: "什么意思", sel: (p) => `「${p}」在这里什么意思？`, all: "这句什么意思？" },
    { label: "怎么连读", sel: (p) => `「${p}」这里是怎么连读的？`, all: "这句哪里有连读、弱读？" },
    { label: "怎么读", sel: (p) => `「${p}」原声里怎么读？我为什么没听出来？`, all: "这句我没听出来，原声里难在哪？" },
  ];
  function askBar() {
    return h("form", { class: "ll-ask", id: "ll-ask", onsubmit: (e) => { e.preventDefault(); sendAsk(); } },
      h("div", { class: "ll-quick", id: "ll-quick" }),
      h("div", { class: "composer-box" },
        h("div", { class: "ll-scope", id: "ll-scope" },
          h("button", { type: "button", class: "ll-scope-t", onclick: toggleScope }),
          h("button", { type: "button", class: "ll-scope-x", onclick: clearSel, "aria-label": "取消选中" }, "✕")),
        h("textarea", { id: "ll-q", rows: 1, placeholder: "问 Iris，如 work as?", enterkeyhint: "send",
          onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendAsk(); } },
          oninput: (e) => { e.target.style.height = "auto"; e.target.style.height = `${Math.min(120, e.target.scrollHeight)}px`; } }),
        h("button", { type: "submit", class: "cbtn ll-send", "aria-label": "发送" }, "↑")));
  }
  // 问题挂在哪一句：有选中的词就是那句，不然是当前这句（和顶部显示的同一句）；点一下改成「整段」
  const scopeI = () => (st.askAll ? null : st.sel?.i ?? st.S[st.k]?.i);
  function syncAsk() {
    const b = $("#ll-scope"), q = $("#ll-quick");
    if (!b) return;
    const i = scopeI();
    const s = i != null ? st.S[kOf(i)] : null;
    const sel = st.sel && !st.askAll ? phrase(s, st.sel.js) : null;
    const t = b.querySelector(".ll-scope-t");
    t.replaceChildren(...(i == null ? ["问整段"] : sel ? [h("span", { class: "ll-scope-q" }, sel), h("span", { class: "ll-scope-n" }, `第 ${i} 句`)] : [`第 ${i} 句`]));
    t.title = i == null ? "点一下改回问当前这句" : sel ? "" : "点一下改成问整段";
    b.classList.toggle("all", i == null);
    b.classList.toggle("sel", !!sel);
    $("#ll-q").placeholder = sel ? "问这几个词…" : i == null ? "问整段的问题" : "问 Iris，如 work as?";
    if (!q) return;
    q.replaceChildren(...(i == null ? [] : [
      ...QUICK.map((x) => h("button", { type: "button", class: "ll-qbtn", onclick: () => sendAsk(sel ? x.sel(sel) : x.all) }, x.label)),
      sel ? h("button", { type: "button", class: "ll-qbtn", onclick: async () => { if (await playSel(0.6)) await playSel(1); } }, "▶ 听这几个词") : null,
    ].filter(Boolean)));
  }
  function toggleScope() {
    if (st.sel && !st.askAll) return;
    st.askAll = !st.askAll;
    syncAsk();
  }
  async function sendAsk(preset) {
    const ta = $("#ll-q");
    const q = (preset || ta.value).trim();
    if (!q) return;
    const i = scopeI(), id = st.id, key = i == null ? "all" : i;
    const words = i != null && st.sel?.i === i ? [...st.sel.js].sort((a, b) => a - b) : [];
    if (!preset) { ta.value = ""; ta.style.height = "auto"; }
    audio.pause();
    const qa = (D().qa ||= []);
    st.pending.add(key);
    if (i != null) st.showQa.add(i);
    // 问完选中就清掉（标成「不会」的记号留着）
    if (words.length) st.sel = null;
    syncAsk();
    if (st.tab !== "listen") setTab("listen"); else if (i == null) renderBody(); else renderRow(i);
    (i == null ? $(".ll-general") : $(`#ll-s-${i}`))?.scrollIntoView({ block: "center", behavior: "smooth" });
    try {
      const r = await api(`/api/listen-lab/${id}/ask`, jsonBody("POST", { i, q, words }));
      if (st.id !== id) return;
      qa.push(r);
    } catch (err) { if (st.id === id) { toast(err.message); if (!preset) ta.value = q; } }
    finally {
      st.pending.delete(key);
      if (st.id === id) { if (i == null) renderBody(); else renderRow(i); }
    }
  }

  // ---------- 卡点清单 ----------
  function stuckList() {
    const marks = D().marks || {}, qa = D().qa || [];
    const set = new Set([...Object.keys(marks).map(Number), ...qa.filter((x) => x.i != null).map((x) => x.i), ...(D().stuck2 || [])]);
    return st.S.filter((s) => set.has(s.i));
  }
  function renderStuck() {
    const rows = stuckList();
    if (!rows.length) return h("div", { class: "empty" }, "还没有卡点。听的时候没听出的词点一下掀开，就会记在这里。");
    const qa = D().qa || [];
    return h("ul", { class: "ll-stuck-list" }, ...rows.map((s) => {
      const marks = marksOf(s.i) || {};
      const k = st.S.indexOf(s);
      const focus = Object.entries(marks).filter(([, v]) => v === "focus").map(([j]) => Number(j));
      const peek = Object.entries(marks).filter(([, v]) => v === "peek").length;
      return h("li", { class: "ll-stuck-item", onclick: () => { setTab("listen"); st.showQa.add(s.i); playSentence(k); } },
        h("span", { class: `ll-no ${(D().stuck2 || []).includes(s.i) ? "b2" : ""}` }, s.i),
        h("div", { class: "ll-main" },
        h("div", { class: "ll-text" }, ...s.w.flatMap((w, j) => [j ? " " : "", h("span", { class: `ll-w ${marks[j] ? `m-${marks[j]}` : ""}` }, w[2])])),
        h("div", { class: "muted ll-stuck-words" }, [peek ? `掀开 ${peek + focus.length} 个词` : null,
          focus.length ? `不会：${focus.map((j) => clean(s.w[j][2])).join("、")}` : null,
          qa.some((x) => x.i === s.i) ? "问过" : null].filter(Boolean).join(" · "))));
    }));
  }
  function setTab(t) {
    st.tab = t;
    document.querySelectorAll(".ll-tab").forEach((b, n) => b.classList.toggle("on", (n === 0 && t === "listen") || (n === 1 && t === "stuck")));
    const c = document.querySelectorAll(".ll-tab")[1];
    if (c) c.textContent = `卡点 ${stuckList().length || ""}`;
    renderBody();
  }

  // 听完一遍：第二遍盲听（遮住原文、从头放，「没懂」变成「还卡」）
  async function passMenu() {
    const two = pass() === 2;
    const choice = await chooseDialog(two ? "第二遍盲听中。卡点清单里会单独标出「第二遍还卡」的句子。" : "听完一遍了？\n\n建议原文全部遮住，从头再盲听一遍：第一遍卡过的地方这次通了没有，你自己马上能感觉到。",
      two ? [{ label: "回到第一遍", value: "one" }, { label: "从头再听", value: "restart", class: "primary" }]
        : [{ label: "先不用", value: null }, { label: "开始第二遍", value: "two", class: "primary" }]);
    if (!choice) return;
    if (choice === "one") {
      // 回到第一遍：两遍掀开的词合在一起
      D().pass = 1;
      const m1 = D().marks1 || {};
      for (const [i, mk] of Object.entries(D().marks || {})) m1[i] = { ...(m1[i] || {}), ...mk };
      D().marks = m1; delete D().marks1;
    }
    else {
      D().pass = 2; st.reveal = false; st.sel = null;
      // 第二遍：上一遍掀开的词重新遮上（记录留在热度和卡点里）
      if (!two) { D().marks1 = D().marks; D().marks = {}; }
    }
    save(true);
    render();
    if (choice !== "one") playSentence(0);
  }

  // ---------- 顶部：热度条、进度、按钮状态 ----------
  function drawHeat() {
    const box = $("#ll-heat");
    if (!box || !st.m) return;
    const dur = st.m.duration || 1;
    const h1 = D().heat || {}, h2 = D().heat2 || {};
    const max = Math.max(3, ...Object.values(h1), ...Object.values(h2));
    const bars = st.S.map((s, k) => {
      const end = k + 1 < st.S.length ? st.S[k + 1].s : dur;
      const a = (h1[s.i] || 0) / max, b = (h2[s.i] || 0) / max;
      return h("i", { class: `ll-bar ${marksOf(s.i) != null ? "stuck" : ""}`, style: `left:${(s.s / dur) * 100}%;width:${Math.max(0.3, ((end - s.s) / dur) * 100)}%;--a:${a.toFixed(2)};--b:${b.toFixed(2)}` });
    });
    const head = $("#ll-head");
    box.replaceChildren(...bars, head || h("i", { class: "ll-head", id: "ll-head" }));
    drawHead();
  }
  function drawHead() {
    const head = $("#ll-head"), time = $("#ll-time");
    if (!head || !st.m) return;
    head.style.left = `${(audio.currentTime / (st.m.duration || 1)) * 100}%`;
    time.textContent = fmt(audio.currentTime);
  }
  function seekHeat(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const t = ((e.clientX - r.left) / r.width) * (st.m.duration || 0);
    playSentence(idxAt(t));
  }
  // 换当前句：能掀词的那几行跟着换
  function setK(k, scroll = false) {
    if (st.drag) { st.pendingK = k; return; }
    const old = st.k;
    st.k = k;
    if (st.tab === "listen") {
      const touch = new Set([old - 1, old, k - 1, k].filter((x) => x >= 0 && x < st.S.length));
      for (const x of touch) renderRow(st.S[x].i);
    }
    markCurrent(scroll);
  }
  function markCurrent(scroll = false) {
    const k = st.k;
    document.querySelectorAll(".ll-s.now").forEach((x) => x.classList.remove("now"));
    const i = st.S[k]?.i;
    const row = i != null && $(`#ll-s-${i}`);
    if (row) {
      row.classList.add("now");
      if (scroll || !audio.paused) {
        const r = row.getBoundingClientRect(), top = innerHeight * 0.32, bottom = innerHeight * 0.62;
        if (r.top < top || r.bottom > bottom) row.scrollIntoView({ block: "center", behavior: scroll ? "instant" : "smooth" });
      }
    }
    syncAsk();
    drawHead();
  }
  function syncPlay() {
    const b = $("#ll-play");
    if (b) { b.textContent = audio.paused ? "▶" : "❚❚"; b.setAttribute("aria-label", audio.paused ? "播放" : "暂停"); }
  }
  function toggleMode() { st.mode = st.mode === "cont" ? "stop" : "cont"; $("#ll-mode").textContent = st.mode === "stop" ? "逐句停" : "连续"; if (!audio.paused && !st.clip && st.lock == null) st.stopAt = st.mode === "stop" ? st.S[st.k].e + 0.15 : null; }
  function cycleRate() { st.rate = st.rate === 1 ? 0.85 : st.rate === 0.85 ? 0.7 : 1; if (!st.clip) audio.playbackRate = st.rate; $("#ll-rate").textContent = `${st.rate}x`; }
  function toggleReveal() { st.reveal = !st.reveal; $("#ll-reveal").classList.toggle("on", st.reveal); renderBody(); }

  // 电脑上：空格 播放/暂停，← → 上一句 / 下一句，R 重听，S 没懂
  addEventListener("keydown", (e) => {
    if (currentPage !== "listen" || st.id == null || e.target.closest?.("textarea,input") || e.ctrlKey || e.metaKey || e.altKey) return;
    const act = { " ": togglePlay, ArrowLeft: prev, ArrowRight: next, r: replay, R: replay, s: stuck, S: stuck }[e.key];
    if (act) { e.preventDefault(); act(); }
  });

  function leave() { audio.pause(); if (st.id != null) save(true); }
  function subLevel() { return st.id != null ? { title: st.m?.title || "听力", back: close } : null; }
  function load() { if (st.id != null && st.m) { render(); setTopbar(); } else loadList(); }
  return { load, leave, subLevel };
})();

window.ListenLab = ListenLab;
PAGES.listen = { title: "听力", load: () => ListenLab.load(), subLevel: () => ListenLab.subLevel() };
