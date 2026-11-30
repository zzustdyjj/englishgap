// 听力板块（独立试验，先不接 GAP 库）：按句精听。
// 列表：「资料」里有原声、切好句子的音频 / 视频。详情：原文默认遮住，按句跳转；
// 「没懂」→ 这一句就地展开，点出卡住的词（没听出 / 不认识）→ 听这个词的原声切片（慢、原速、放回整句），
// 看它在原声里怎么读、在这句里什么意思；还有疑问就在底部打字问 Iris，回答批注在这一句下面。
// 依赖 app.js 的 h / $ / api / jsonBody / toast / setTopbar / presentSubpage / rememberParentScroll / PAGES / currentPage。

const ListenLab = (() => {
  const audio = new Audio();
  audio.preload = "auto";
  const st = {
    list: null, id: null, m: null, S: [], data: {}, k: 0, rate: 1, mode: "cont", reveal: false,
    open: null,        // 展开的句号（标词 / 讲解）
    picking: false,    // 展开的那句是否在标词
    tab: "listen", ask: null, askAll: false, pending: new Set(), stopAt: null, seq: 0, saveTimer: null, entering: false,
  };
  const KEY_SAVE = ["marks", "heat", "heat2", "pass", "stuck2", "pos"];
  const fmt = (t) => { t = Math.max(0, t || 0); return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`; };
  const root = () => $("#ll-root");
  const D = () => st.data;
  const marksOf = (i) => (D().marks || {})[i];
  const pass = () => D().pass || 1;

  // ---------- 保存（标记、热度、位置；讲解和问答由服务器存） ----------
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
    const k = idxAt(t);
    if (k !== st.k) { st.k = k; markCurrent(); }
    drawHead();
    if (!audio.paused) raf = requestAnimationFrame(tick);
  }
  audio.addEventListener("play", () => { if (!raf) raf = requestAnimationFrame(tick); syncPlay(); });
  audio.addEventListener("pause", () => { syncPlay(); if (st.id != null) { D().pos = audio.currentTime; save(); } });
  audio.addEventListener("ended", () => { st.stopAt = null; syncPlay(); });

  // 播放一段：[from, to)；to 为空就一直往下放（连续模式）
  function playRange(from, to, rate = st.rate) {
    st.seq++;
    st.onStop = null;
    audio.playbackRate = rate;
    audio.currentTime = Math.max(0, from);
    st.stopAt = to;
    return audio.play().catch(() => {});
  }
  // 播放并等它停下（用于词的切片：慢 → 原速 → 整句）
  function playAndWait(from, to, rate) {
    return new Promise((resolve) => {
      playRange(from, to, rate);
      const seq = st.seq;
      st.onStop = () => resolve(seq === st.seq);
    });
  }
  const sentEnd = (k) => (st.mode === "stop" ? st.S[k].e + 0.15 : null);
  function playSentence(k, { count = true } = {}) {
    k = Math.max(0, Math.min(st.S.length - 1, k));
    st.k = k;
    if (count) bump(st.S[k].i);
    playRange(st.S[k].s - 0.05, sentEnd(k));
    markCurrent(true);
  }
  function togglePlay() {
    if (!audio.paused) { audio.pause(); return; }
    const k = idxAt(audio.currentTime);
    // 逐句模式：从当前句开头放到句尾；连续模式：从停下的地方接着放
    if (st.mode === "stop") playRange(audio.currentTime >= st.S[k].e - 0.1 && k + 1 < st.S.length ? st.S[k + 1].s - 0.05 : audio.currentTime,
      sentEnd(audio.currentTime >= st.S[k].e - 0.1 && k + 1 < st.S.length ? k + 1 : k));
    else playRange(audio.currentTime, null);
  }
  function prev() {
    const k = idxAt(audio.currentTime);
    playSentence(audio.currentTime - st.S[k].s > 1.2 ? k : k - 1);
  }
  const next = () => playSentence(idxAt(audio.currentTime) + 1, { count: false });
  const replay = () => playSentence(idxAt(audio.currentTime));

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
      h("p", { class: "muted ll-intro" }, "按句精听：原文先遮住，哪句没听懂就点「没懂」，标出卡住的词，听它的原声。音频、视频在「资料」里上传。"),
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
    st.entering = true;
    root().replaceChildren(h("div", { class: "muted ll-loading" }, "加载中…"));
    let m;
    try { m = await api(`/api/listen-lab/${id}`); }
    catch (err) { toast(err.message); st.id = null; return loadList(); }
    if (st.id !== id || currentPage !== "listen") return;
    st.m = m; st.S = m.sentences; st.data = m.state || {};
    st.open = null; st.picking = false; st.ask = null; st.askAll = false; st.tab = "listen"; st.reveal = false;
    audio.src = m.audio_url;
    audio.playbackRate = st.rate;
    const pos = D().pos || 0;
    st.k = idxAt(pos);
    audio.addEventListener("loadedmetadata", () => { if (st.id === id) audio.currentTime = st.S[st.k]?.s || 0; }, { once: true });
    setTopbar();
    render();
    presentSubpage();
    st.entering = false;
    if (pos > 1) toast(`从第 ${st.S[st.k].i} 句（${fmt(st.S[st.k].s)}）接着听`);
  }

  function close() {
    audio.pause();
    save(true);
    st.id = null; st.m = null;
    setTopbar();
    loadList();
    return true;
  }

  function render() {
    const m = st.m;
    root().replaceChildren(
      h("div", { class: "ll-player" },
        h("div", { class: "ll-heat", id: "ll-heat", onclick: (e) => seekHeat(e) }, h("i", { class: "ll-head", id: "ll-head" })),
        h("div", { class: "ll-row" },
          h("span", { class: "ll-time", id: "ll-time" }, `0:00 / ${fmt(m.duration)}`),
          h("span", { class: "ll-pass" }, pass() === 2 ? "第二遍盲听" : ""),
          h("button", { type: "button", class: "ghost ll-chip", id: "ll-mode", onclick: toggleMode, title: "逐句：每句放完停下" }, st.mode === "stop" ? "逐句停" : "连续"),
          h("button", { type: "button", class: "ghost ll-chip", id: "ll-rate", onclick: cycleRate }, `${st.rate}x`),
          h("button", { type: "button", class: "ghost ll-chip", id: "ll-reveal", onclick: toggleReveal }, st.reveal ? "遮住原文" : "显示原文")),
        h("div", { class: "ll-ctrl" },
          h("button", { type: "button", class: "ll-btn", onclick: prev, "aria-label": "上一句" }, "⏮", h("small", {}, "上一句")),
          h("button", { type: "button", class: "ll-btn", onclick: replay, "aria-label": "重听这句" }, "↺", h("small", {}, "重听")),
          h("button", { type: "button", class: "ll-btn ll-play", id: "ll-play", onclick: togglePlay, "aria-label": "播放" }, "▶"),
          h("button", { type: "button", class: "ll-btn", onclick: next, "aria-label": "下一句" }, "⏭", h("small", {}, "下一句")),
          h("button", { type: "button", class: "ll-btn ll-stuck", onclick: () => stuck(), "aria-label": "没懂" }, "?", h("small", {}, pass() === 2 ? "还卡" : "没懂"))),
        h("div", { class: "ll-tabs" },
          h("button", { type: "button", class: `ll-tab ${st.tab === "listen" ? "on" : ""}`, onclick: () => setTab("listen") }, "逐句"),
          h("button", { type: "button", class: `ll-tab ${st.tab === "stuck" ? "on" : ""}`, onclick: () => setTab("stuck") }, `卡点 ${stuckList().length || ""}`),
          h("button", { type: "button", class: "ll-tab", onclick: passMenu }, pass() === 2 ? "第二遍 ▾" : "听完了 ▾"))),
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

  function sentRow(s, k) {
    const i = s.i, marks = marksOf(i), opened = st.open === i;
    const shown = st.reveal || opened || marks != null;
    const words = s.w.map((w, j) => {
      const tag = marks?.[j];
      // 标词时每个词是一个按钮（interaction.js 按最近的按钮 / li[data-tap] 认点按，不然会点到整行）
      return h("span", { class: `ll-w ${shown ? "" : "mask"} ${tag ? `m-${tag}` : ""}`, role: opened && st.picking ? "button" : null,
        onclick: opened && st.picking ? (e) => { e.stopPropagation(); cycleMark(i, j); } : null }, w[2]);
    });
    const qa = (D().qa || []).filter((x) => x.i === i);
    const stuck2 = (D().stuck2 || []).includes(i);
    return h("li", { class: `ll-s ${opened ? "open" : ""} ${marks != null ? "stuck" : ""}`, id: `ll-s-${i}`, "data-k": k,
      onclick: () => { if (!opened) playSentence(k); } },  // 展开的那句只认里面的按钮
      h("div", { class: "ll-s-head" },
        h("span", { class: "ll-no" }, i), h("span", { class: "ll-at" }, fmt(s.s)),
        marks != null ? h("span", { class: "ll-badge" }, "卡过") : null,
        stuck2 ? h("span", { class: "ll-badge b2" }, "第二遍还卡") : null,
        qa.length ? h("span", { class: "ll-badge q" }, `问过 ${qa.length}`) : null,
        !opened && (marks != null || qa.length) ? h("button", { type: "button", class: "ghost ll-mini", onclick: (e) => { e.stopPropagation(); expand(i, false); } }, "展开") : null),
      h("div", { class: "ll-text" }, ...words.flatMap((w, j) => (j ? [" ", w] : [w]))),
      opened ? panel(s, k) : null,
      opened || st.pending.has(i) ? qaNodes(qa, i) : null);
  }

  // 展开的那句：标词 → 讲解
  function panel(s, k) {
    const i = s.i;
    if (st.picking) {
      return h("div", { class: "ll-panel", onclick: (e) => e.stopPropagation() },
        h("div", { class: "muted ll-tip" }, "点出卡住的词：点一下＝没听出（认识，没认出来），再点＝不认识，再点取消。整句都没听懂就直接点「好了」。"),
        h("div", { class: "ll-acts" },
          h("button", { type: "button", class: "ghost", onclick: () => playRange(s.s - 0.05, s.e + 0.15, 0.7) }, "慢放这句"),
          h("button", { type: "button", class: "ghost", onclick: () => playRange(s.s - 0.05, s.e + 0.15, 1) }, "原速重听"),
          h("button", { type: "button", class: "primary", onclick: () => finishPick(i) }, "好了")));
    }
    const marks = marksOf(i) || {};
    const notes = (D().notes || {})[i] || {};
    const picked = Object.entries(marks).filter(([, v]) => v).map(([j, v]) => [Number(j), v]).sort((a, b) => a[0] - b[0]);
    return h("div", { class: "ll-panel", onclick: (e) => e.stopPropagation() },
      picked.length ? h("div", { class: "ll-notes" }, ...picked.map(([j, tag]) => {
        const w = s.w[j], n = notes[j];
        return h("div", { class: `ll-note m-${tag}` },
          h("div", { class: "ll-note-head" },
            h("b", {}, w[2].replace(/[.,!?;:"]+$/, "")),
            h("span", { class: "ll-kind" }, tag === "unknown" ? "不认识" : "没听出"),
            h("button", { type: "button", class: "ghost ll-mini", onclick: () => playWord(w, 0.6) }, "▶ 慢"),
            h("button", { type: "button", class: "ghost ll-mini", onclick: () => playWord(w, 1) }, "▶ 原速")),
          n ? [
            tag === "unknown" && n.meaning ? h("div", { class: "ll-line" }, "📖 ", n.phrase ? h("b", {}, n.phrase, "：") : null, n.meaning) : null,
            n.sound ? h("div", { class: "ll-line" }, "🔊 ", n.sound) : null,
            tag !== "unknown" && n.meaning ? h("div", { class: "ll-line muted" }, "📖 ", n.phrase ? `${n.phrase}：` : "", n.meaning) : null,
          ] : h("div", { class: "ll-line muted" }, st.pending.has(`x${i}`) ? "Iris 在听这句…" : "讲解没出来", st.pending.has(`x${i}`) ? null
            : h("button", { type: "button", class: "ghost ll-mini", onclick: () => explain(i) }, "再试一次")));
      })) : h("div", { class: "muted ll-tip" }, "整句没听懂。可以慢放几遍，或者在下面问 Iris。"),
      h("div", { class: "ll-acts" },
        h("button", { type: "button", class: "ghost", onclick: () => playRange(s.s - 0.05, s.e + 0.15, 0.7) }, "慢放这句"),
        h("button", { type: "button", class: "ghost", onclick: () => playRange(s.s - 0.05, s.e + 0.15, 1) }, "原速重听"),
        h("button", { type: "button", class: "ghost", onclick: () => { st.picking = true; renderRow(i); } }, "改标记"),
        h("button", { type: "button", class: "ghost", onclick: () => collapse(i) }, "收起"),
        h("button", { type: "button", class: "primary", onclick: () => { collapse(i); playSentence(k + 1, { count: false }); } }, "接着听 ▶")));
  }

  function qaNodes(list, key) {
    const out = list.map((x) => h("div", { class: "ll-qa", onclick: (e) => e.stopPropagation() },
      h("div", { class: "ll-q" }, x.q), h("div", { class: "ll-a" }, ...renderMarkdown(x.a))));
    if (st.pending.has(key)) out.push(h("div", { class: "ll-qa" }, h("div", { class: "ll-a muted" }, "Iris 在想…")));
    return out;
  }

  function renderRow(i) {
    const old = $(`#ll-s-${i}`);
    const k = st.S.findIndex((s) => s.i === i);
    if (old && k >= 0) { old.replaceWith(sentRow(st.S[k], k)); markCurrent(); }
  }

  // ---------- 没懂：展开、标词、讲解 ----------
  function stuck() {
    audio.pause();
    st.seq++;
    const k = idxAt(audio.currentTime - 0.05);
    const i = st.S[k].i;
    if (st.tab !== "listen") setTab("listen");
    const marks = (D().marks ||= {});
    if (marks[i] == null) marks[i] = {};
    if (pass() === 2) { const s2 = (D().stuck2 ||= []); if (!s2.includes(i)) s2.push(i); }
    bump(i, 2);
    expand(i, true);
  }
  function expand(i, picking) {
    const prevOpen = st.open;
    st.open = i;
    st.picking = picking;
    st.ask = i; st.askAll = false;
    if (prevOpen != null && prevOpen !== i) renderRow(prevOpen);
    renderRow(i);
    syncAsk();
    $(`#ll-s-${i}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  }
  function collapse(i) {
    st.open = null; st.picking = false;
    renderRow(i);
  }
  function cycleMark(i, j) {
    const marks = ((D().marks ||= {})[i] ||= {});
    marks[j] = marks[j] == null ? "miss" : marks[j] === "miss" ? "unknown" : undefined;
    if (marks[j] === undefined) delete marks[j];
    save();
    renderRow(i);
  }
  async function finishPick(i) {
    st.picking = false;
    save();
    renderRow(i);
    const k = st.S.findIndex((s) => s.i === i), s = st.S[k];
    const marks = marksOf(i) || {};
    const picked = Object.entries(marks).filter(([, v]) => v).map(([j, v]) => [Number(j), v]).sort((a, b) => a[0] - b[0]);
    const ask = explain(i);
    // 没听出的词：慢一遍、原速一遍，最后放回整句
    const misses = picked.filter(([, v]) => v === "miss").map(([j]) => s.w[j]);
    for (const w of misses) {
      if (!(await playWordAndWait(w, 0.6))) return;
      if (!(await playWordAndWait(w, 1))) return;
    }
    if (misses.length || !picked.length) await playAndWait(s.s - 0.05, s.e + 0.15, 1);
    await ask;
  }
  async function explain(i) {
    const marks = marksOf(i) || {};
    const have = (D().notes || {})[i] || {};
    const words = Object.entries(marks).filter(([j, v]) => v && !have[j]).map(([j]) => Number(j));
    if (!words.length) return;
    const id = st.id;
    st.pending.add(`x${i}`);
    renderRow(i);
    try {
      const r = await api(`/api/listen-lab/${id}/explain`, jsonBody("POST", { i, words }));
      if (st.id !== id) return;
      ((D().notes ||= {})[i] = r.notes);
    } catch (err) { if (st.id === id) toast(err.message); }
    finally { st.pending.delete(`x${i}`); if (st.id === id) renderRow(i); }
  }
  // 一个词的原声切片：前后多留一点，不然听着像被掐断
  const playWord = (w, rate) => playRange(w[0] - 0.12, w[1] + 0.12, rate);
  const playWordAndWait = (w, rate) => playAndWait(w[0] - 0.12, w[1] + 0.12, rate);

  // ---------- 打字问 Iris ----------
  function askBar() {
    return h("form", { class: "ll-ask", id: "ll-ask", onsubmit: (e) => { e.preventDefault(); sendAsk(); } },
      h("div", { class: "composer-box" },
        h("button", { type: "button", class: "ll-scope", id: "ll-scope", onclick: toggleScope }, ""),
        h("textarea", { id: "ll-q", rows: 1, placeholder: "问 Iris，如 work as?", enterkeyhint: "send",
          onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendAsk(); } },
          oninput: (e) => { e.target.style.height = "auto"; e.target.style.height = `${Math.min(120, e.target.scrollHeight)}px`; } }),
        h("button", { type: "submit", class: "cbtn ll-send", "aria-label": "发送" }, "↑")));
  }
  // 问题挂在哪一句：默认是当前这句；点一下改成「整段」
  const scopeI = () => (st.askAll ? null : st.ask ?? st.S[idxAt(audio.currentTime - 0.05)]?.i);
  function syncAsk() {
    const b = $("#ll-scope");
    if (!b) return;
    const i = scopeI();
    b.textContent = i == null ? "整段" : `第 ${i} 句`;
    b.classList.toggle("all", i == null);
  }
  function toggleScope() { st.askAll = !st.askAll; if (!st.askAll) st.ask = null; syncAsk(); }
  async function sendAsk() {
    const ta = $("#ll-q");
    const q = ta.value.trim();
    if (!q) return;
    const i = scopeI(), id = st.id, key = i == null ? "all" : i;
    ta.value = ""; ta.style.height = "auto";
    audio.pause();
    const qa = (D().qa ||= []);
    st.pending.add(key);
    if (i != null && st.open !== i) { st.open = i; st.picking = false; }
    if (st.tab !== "listen") setTab("listen"); else if (i == null) renderBody(); else renderRow(i);
    (i == null ? $(".ll-general") : $(`#ll-s-${i}`))?.scrollIntoView({ block: "center", behavior: "smooth" });
    try {
      const r = await api(`/api/listen-lab/${id}/ask`, jsonBody("POST", { i, q }));
      if (st.id !== id) return;
      qa.push(r);
    } catch (err) { if (st.id === id) { toast(err.message); ta.value = q; } }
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
    if (!rows.length) return h("div", { class: "empty" }, "还没有卡点。听的时候哪句没懂，点「没懂」。");
    const notes = D().notes || {}, qa = D().qa || [];
    return h("ul", { class: "ll-stuck-list" }, ...rows.map((s) => {
      const marks = marksOf(s.i) || {};
      const k = st.S.indexOf(s);
      const picked = Object.entries(marks).filter(([, v]) => v);
      return h("li", { class: "ll-stuck-item", onclick: () => { setTab("listen"); expand(s.i, false); playSentence(k, { count: false }); } },
        h("div", { class: "ll-s-head" }, h("span", { class: "ll-no" }, s.i), h("span", { class: "ll-at" }, fmt(s.s)),
          (D().stuck2 || []).includes(s.i) ? h("span", { class: "ll-badge b2" }, "第二遍还卡") : null,
          qa.some((x) => x.i === s.i) ? h("span", { class: "ll-badge q" }, "问过") : null),
        h("div", { class: "ll-text" }, ...s.w.flatMap((w, j) => [j ? " " : "", h("span", { class: `ll-w ${marks[j] ? `m-${marks[j]}` : ""}` }, w[2])])),
        picked.length ? h("div", { class: "muted ll-stuck-words" }, picked.map(([j, v]) => `${s.w[j][2].replace(/[.,!?;:"]+$/, "")}（${v === "unknown" ? "不认识" : "没听出"}${notes[s.i]?.[j]?.sound ? "：" + notes[s.i][j].sound : ""}）`).join("　")) : null);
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
    if (choice === "one") D().pass = 1;
    else { D().pass = 2; st.reveal = false; st.open = null; st.picking = false; }
    save(true);
    render();
    if (choice !== "one") playSentence(0, { count: false });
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
    time.textContent = `${fmt(audio.currentTime)} / ${fmt(st.m.duration)} · 第 ${st.S[st.k]?.i ?? 1} 句`;
  }
  function seekHeat(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const t = ((e.clientX - r.left) / r.width) * (st.m.duration || 0);
    playSentence(idxAt(t));
  }
  function markCurrent(scroll = false) {
    const k = st.k;
    document.querySelectorAll(".ll-s.now").forEach((x) => x.classList.remove("now"));
    const i = st.S[k]?.i;
    const row = i != null && $(`#ll-s-${i}`);
    if (row) {
      row.classList.add("now");
      if (st.open == null && (scroll || !audio.paused)) {
        const r = row.getBoundingClientRect(), top = innerHeight * 0.32, bottom = innerHeight * 0.72;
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
  function toggleMode() { st.mode = st.mode === "cont" ? "stop" : "cont"; $("#ll-mode").textContent = st.mode === "stop" ? "逐句停" : "连续"; if (!audio.paused) st.stopAt = st.mode === "stop" ? st.S[st.k].e + 0.15 : null; }
  function cycleRate() { st.rate = st.rate === 1 ? 0.85 : st.rate === 0.85 ? 0.7 : 1; audio.playbackRate = st.rate; $("#ll-rate").textContent = `${st.rate}x`; }
  function toggleReveal() { st.reveal = !st.reveal; $("#ll-reveal").textContent = st.reveal ? "遮住原文" : "显示原文"; renderBody(); }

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
