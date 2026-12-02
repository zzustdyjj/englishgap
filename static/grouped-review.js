// 复习（2026-11-23 改版）：一次一张卡，只有问题，自己在心里想；点一下看答案。
// 只有一个「还不熟」：不点就算记得。左右划换卡（往左下一张，往右上一张），左边小横条是今天的队列（预览为主，点也能跳）。
// 排期在 core/review-v3.js：当天重练（隔开几张、约 1 分钟 → 约 10 分钟）+ 按天台阶（1、3、7、15、30、90 天，然后毕业）。
// 进度本机和服务器各存一份（用较新的），每次复习另记一条日志（/api/review/log），以后换更聪明的排期用。
(() => {
  const stage = $("#grouped-review-cards");
  for (const id of ["#grouped-review-progress", "#grouped-review-next", "#grouped-review-tabs"]) $(id).hidden = true;
  const R = ReviewV3;
  const WEEK = "日一二三四五六";
  let deck = [], byId = new Map(), progress, key, account, current = 0, pushTimer = 0;

  // 凌晨 4 点前还算前一天（和夜里整理用同一条分界线）
  const today = shanghaiStudyDay;
  const shortDay = day => `${Number(day.slice(5, 7))}/${Number(day.slice(8, 10))}`;
  function dayText(day) {
    const n = R.daysBetween(day, today());
    return `${shortDay(day)} 周${WEEK[new Date(day + "T00:00:00").getDay()]} · ${n <= 0 ? "今天" : n === 1 ? "昨天" : `${n} 天前`}`;
  }
  const catOf = card => LEGACY_CATEGORY[card.category] || card.category;
  const colorOf = card => CAT_COLORS[catOf(card)] || "#8c8590";
  const entries = () => progress?.today?.entries || [];

  function save() {
    progress.savedAt = new Date().toISOString();
    try { localStorage.setItem(key, JSON.stringify(progress)); } catch {}
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => api("/api/review/progress", jsonBody("PUT", { progress })).catch(() => {}), 600);
  }
  const log = r => r && api("/api/review/log", jsonBody("POST", { entry: r })).catch(() => {});

  // 划走时在卡片下面闪一下：3 天后见 / 一会儿再来
  function flash(text) {
    if (!text) return;
    const el = h("div", { class: "rv-flash", role: "status" }, text);
    stage.append(el);
    setTimeout(() => el.remove(), 1400);
  }

  // ---------- 上面一排细竖条：今天的队列，一张卡一条，多了自动换行 ----------
  // 颜色是类别；做完的变淡；重练的是空心；换一天学的卡之间空一格。
  // 当前这张最长，两边依次变短，像一道起伏；换卡时条不重建，只改长短，所以能平滑过渡。
  // 点一下跳到那张；按住左右拖，经过哪条就到哪张。
  const WAVE = [1, .62, .32, .12]; // 离当前 0、1、2、3 张时多出来的长度比例
  function rail() {
    const es = entries();
    const group = e => e.kind === "again" ? "again" : byId.get(e.id)?.learnedOn;
    const cells = [];
    es.forEach((e, i) => {
      const section = group(e);
      if (i && section !== group(es[i - 1])) cells.push(h("span", { class: "rv-bar-gap", "aria-hidden": "true" }));
      const label = section === "again" ? "再来一次" : section ? shortDay(section) : "";
      cells.push(h("button", { type: "button", class: "rv-bar", "data-i": i, style: `--c:${colorOf(byId.get(e.id) || {})}`,
        "aria-label": `第 ${i + 1} 张 · ${label}`, onclick: () => jump(i) }));
    });
    const nav = h("nav", { class: `rv-bars${cells.length > 120 ? " dense" : ""}`, "aria-label": "今天的队列" }, ...cells);
    nav.dataset.sig = es.map(e => e.id + e.kind).join(",");
    dragBars(nav);
    return nav;
  }
  function paintRail(nav) {
    const es = entries();
    nav.querySelectorAll(".rv-bar").forEach(b => {
      const i = +b.dataset.i, e = es[i], d = Math.abs(i - current);
      b.className = ["rv-bar", e.res && "seen", i === current && "now", e.kind === "again" && "redo"].filter(Boolean).join(" ");
      b.style.setProperty("--w", WAVE[d] ?? 0);
      if (i === current) b.setAttribute("aria-current", "step"); else b.removeAttribute("aria-current");
    });
  }
  function jump(i) {
    if (i === current || !entries()[i]) return;
    current = i; haptic("tick"); render();
  }
  // 按住拖：找手指最近的那条（同一行优先），不用正好压在 3px 的条上
  function dragBars(nav) {
    let id = null;
    const pick = (x, y) => {
      let best = null, min = Infinity;
      for (const b of nav.querySelectorAll(".rv-bar")) {
        const r = b.getBoundingClientRect();
        const d = Math.abs(x - (r.left + r.width / 2)) + 3 * Math.abs(y - (r.top + r.height / 2));
        if (d < min) { min = d; best = b; }
      }
      if (best) jump(+best.dataset.i);
    };
    nav.addEventListener("pointerdown", e => {
      if (e.button) return;
      id = e.pointerId; nav.setPointerCapture(id); nav.classList.add("dragging");
      pick(e.clientX, e.clientY);
    });
    nav.addEventListener("pointermove", e => { if (e.pointerId === id) pick(e.clientX, e.clientY); });
    const end = e => { if (e.pointerId === id) { id = null; nav.classList.remove("dragging"); } };
    nav.addEventListener("pointerup", end);
    nav.addEventListener("pointercancel", end);
  }

  // 同一段对话里的别的卡（拓展里折叠着）
  function siblings(card) {
    const ep = card.episode;
    if (!ep || ep.index == null) return [];
    return deck.filter(o => o.id !== card.id && !o.reviewDuplicateOf && o.learnedOn === card.learnedOn && o.episode?.index === ep.index);
  }

  // ---------- 当时的对话：一个小窗，里面是出处前后几轮原话，上下滑着看；当时问的那句高亮、居中 ----------
  const contexts = new Map(); // 卡 id → 取回来的前后文（这次打开页面里缓存）
  function contextBox(card) {
    const body = h("div", { class: "rv-ctx-body" }, h("p", { class: "rv-ctx-empty" }, "正在取当时的对话…"));
    const day = h("span", { class: "rv-ctx-day" });
    const box = h("section", { class: "rv-ctx" },
      h("div", { class: "rv-ctx-top" }, h("h3", {}, "当时的对话"), day, h("span", { class: "rv-grow" }),
        h("button", { type: "button", class: "rv-ctx-go", onclick: () => openSource(card) }, "去原对话 ›")),
      body);
    const fill = (c) => {
      day.textContent = dayText(c.day);
      const focus = new Set(c.focus);
      const rows = c.messages.map(m => h("div", { class: `rv-msg ${m.role === "user" ? "me" : "iris"}${focus.has(m.id) ? " focus" : ""}` },
        m.images?.length ? h("div", { class: "rv-msg-imgs" }, ...m.images.map(url => h("button", { type: "button", "aria-label": "看大图",
          onclick: (e) => openLightbox(url, e.currentTarget.querySelector("img")) }, h("img", { src: url, alt: "", loading: "lazy" })))) : null,
        m.text ? h("p", {}, m.text) : null));
      body.replaceChildren(c.more_before ? h("p", { class: "rv-ctx-more" }, "更早的在原对话里") : "", ...rows,
        c.more_after ? h("p", { class: "rv-ctx-more" }, "后面还有，去原对话看") : "");
      requestAnimationFrame(() => {
        const f = body.querySelector(".rv-msg.focus");
        if (f) body.scrollTop += f.getBoundingClientRect().top - body.getBoundingClientRect().top - (body.clientHeight - f.offsetHeight) / 2;
      });
    };
    const have = contexts.get(card.id);
    if (have) fill(have);
    else api(`/api/review/context/${card.id}`).then(c => { contexts.set(card.id, c); if (body.isConnected) fill(c); })
      .catch(() => body.replaceChildren(...(card.asked?.length ? card.asked.map(t => h("div", { class: "rv-msg me focus" }, h("p", {}, t)))
        : [h("p", { class: "rv-ctx-empty" }, "当时的对话已经不在了")])));
    return box;
  }
  // 跳回原对话的那个位置；在那里按返回，回到复习的这张卡
  function openSource(card) {
    const c = contexts.get(card.id);
    const conv = c?.conv ?? card.src?.conv, msg = c?.focus?.[0] ?? card.src?.msg;
    if (conv == null) return toast("当时的对话已经不在了");
    state.dayFromReview = true;
    openDay(conv, msg);
  }

  // ---------- 一张卡 ----------
  // 没有卡片框：问题（衬线大字）→ 一小段细线 → 答案 → 拓展（默认展开）→ 当时的对话（小窗）；ⓘ 在问题右边；底部左「还不熟」，右边写着划走会怎样
  const icon = (d, w = 1.8) => { const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
    svg.innerHTML = `<path d="${d}" fill="none" stroke="currentColor" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`; return svg; };
  const ICON = { again: "M4 12a8 8 0 1 0 2.4-5.7M4 4v4h4", done: "M5 12l5 5L20 7", left: "M19 12H5M11 6l-6 6 6 6",
    info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5v.5" };
  // 划走会怎样（只预演，不改进度）；重练的卡和点了还不熟的只写「下一张」，用户不用感知后台怎么排
  function outcome(e) {
    if (!e || e.kind === "again" || e.res) return "下一张";
    const r = R.pass(JSON.parse(JSON.stringify(progress)), current, today(), Date.now());
    return r?.rating === "grad" ? "毕业" : r?.text || "下一张";
  }
  function updateCount() {
    const es = entries(), top = $("#rv-top-count");
    if (top) top.replaceChildren(String(es.filter(x => x.res).length), h("span", {}, ` / ${es.length}`));
  }
  function render() {
    const es = entries();
    if (!es.length) return renderDone();
    if (!es[current]) current = Math.max(0, R.next(progress, -1, Date.now()));
    if (current < 0 || !es[current]) return renderDone();
    const e = es[current], card = byId.get(e.id);
    const shown = e.shown || !!e.res;
    updateCount();

    const head = h("div", { class: "rv-head2" }, h("h2", { class: "rv-q" }, card.reviewPrompt),
      shown && h("button", { type: "button", class: "rv-info-btn", "aria-label": "这张卡的信息", onclick: () => openInfo(card) }, icon(ICON.info)));
    const parts = [head, card.audio && h("audio", { src: card.audio, controls: true, preload: "none" })];
    if (!shown) parts.push(h("button", { type: "button", class: "sr-only", onclick: () => reveal() }, "看答案"));
    else {
      parts.push(h("div", { class: "rv-rule", "aria-hidden": "true" }),
        h("section", { class: "rv-answer gap-library-content md" }, ...renderMarkdown(card.answer)));
      // 拓展：更正、同一段对话里的别的卡（默认展开）。当时的截图不放这里：在「当时的对话」小窗里
      const extra = [
        card.episode?.fix && h("p", {}, "更正：" + card.episode.fix),
        ...siblings(card).map(o => h("details", { class: "rv-sib", open: "" }, h("summary", {}, o.reviewPrompt), h("div", { class: "gap-library-content md" }, ...renderMarkdown(o.answer)))),
      ].filter(Boolean);
      if (extra.length) parts.push(h("section", { class: "rv-sec" }, h("h3", {}, "拓展"), ...extra));
      if (card.src) parts.push(contextBox(card));
      else {
        // 找不到原对话的旧卡：当时的截图、当时的问题各自一栏
        if (card.images?.length) parts.push(h("section", { class: "rv-sec" }, h("h3", {}, "当时的截图"), h("div", { class: "rv-images" }, ...card.images.slice(0, 3).map(url =>
          h("button", { type: "button", onclick: (e) => openLightbox(url, e.currentTarget.querySelector("img")), "aria-label": "看大图" }, h("img", { src: url, alt: "", loading: "lazy" }))))));
        if (card.asked?.length) parts.push(h("section", { class: "rv-sec" }, h("h3", {}, "当时的问题"), ...card.asked.map(t => h("p", {}, t))));
      }
    }
    const cardEl = h("article", { class: `rv-card2${shown ? " revealed" : ""}` }, ...parts.filter(Boolean));
    swipe(cardEl);
    const again = e.res === "again";
    const actions = h("div", { class: "rv-foot" },
      shown && h("button", { type: "button", class: `rv-again2${again ? " on" : ""}`, disabled: again ? "" : null, onclick: () => markAgain() },
        icon(again ? ICON.done : ICON.again, again ? 2 : 1.8), "还不熟"),
      h("span", { class: "rv-grow" }),
      shown && h("button", { type: "button", class: "rv-next2", onclick: () => advance() }, icon(ICON.left), outcome(e)));
    // 队列没变（同样的卡、同样的顺序）就留着原来的条，只改长短和状态，起伏才能滑过去
    let queue = stage.querySelector(".rv-bars");
    const main = h("div", { class: "rv-main" }, cardEl, actions);
    if (queue && queue.dataset.sig === es.map(x => x.id + x.kind).join(",")) stage.querySelector(".rv-main").replaceWith(main);
    else { const refocus = queue?.contains(document.activeElement); queue = rail(); stage.replaceChildren(queue, main); if (refocus) queue.dataset.refocus = "1"; }
    paintRail(queue);
    if (queue.dataset.refocus) { delete queue.dataset.refocus; queue.querySelector(".now")?.focus({ preventScroll: true }); }
  }

  function reveal() {
    const e = entries()[current];
    if (!e || e.shown) return;
    e.shown = true;
    haptic("tick");
    save(); render();
  }

  // 往下走：看过答案、没点「还不熟」的就算记得；没看答案的先跳过（还亮着，回头再来）
  function advance() {
    const e = entries()[current];
    if (e && e.shown && !e.res) { log(R.pass(progress, current, today(), Date.now())); save(); }
    const n = R.next(progress, current, Date.now());
    if (n < 0) renderDone(); else { current = n; haptic("tick"); render(); }
  }
  function back() {
    if (current <= 0) return;
    current -= 1; render();
  }
  function markAgain() {
    const r = R.again(progress, current, today(), Date.now());
    if (!r) return;
    log(r); haptic("tick"); save(); render();
  }

  function swipe(el) {
    let start;
    el.addEventListener("pointerdown", ev => {
      if (!ev.isPrimary || ev.target.closest("button, audio, a, summary")) return; // 「当时的对话」小窗里左右划也是翻卡
      start = { id: ev.pointerId, x: ev.clientX, y: ev.clientY };
    });
    el.addEventListener("pointercancel", () => { start = null; });
    el.addEventListener("pointerup", ev => {
      if (start?.id !== ev.pointerId) return;
      const dx = ev.clientX - start.x, dy = ev.clientY - start.y;
      start = null;
      if (drawerSwipeOwns(ev.pointerId)) return; // 复习页不再用右划开菜单（见 app.js startDrawerSwipe）；留着以防万一
      if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.4) dx < 0 ? advance() : back();
      else if (Math.hypot(dx, dy) < 8 && !entries()[current]?.shown && !entries()[current]?.res) reveal(); // 点卡片任何地方都能看答案
    });
  }
  addEventListener("keydown", ev => {
    if (currentPage !== "grouped-review" || ev.target.closest?.("input, textarea, button") || !stage.querySelector(".rv-card2")) return;
    if (ev.key === "ArrowRight") advance();
    else if (ev.key === "ArrowLeft") back();
    else if (ev.key === " " || ev.key === "Enter") { ev.preventDefault(); reveal(); }
  });

  // ---------- ⓘ 抽屉：类别和问题、节奏（台阶图）、其他信息、两个按钮 ----------
  function openInfo(card) {
    const c = progress.cards[card.id];
    const role = card.role === "side" || card.role === "error" ? "伴随卡" : card.role === "main" ? "主卡" : "";
    const at = c?.grad ? R.LADDER.length : c ? c.level : -1;
    const steps = [...R.LADDER.map(d => `${d} 天`), "毕业"].map((label, i) => h("div", { class: `rv-step${i < at ? " past" : i === at ? " now" : ""}` },
      h("i", { style: `height:${14 + i * 9}px` }), h("span", {}, label)));
    const rows = [
      ["方向", [card.direction, role].filter(Boolean).join(" · ")],
      ["学的", dayText(card.learnedOn)],
      ["复习", `${c?.reps || card.reviewCount || 0} 次${c?.lapses ? ` · 忘过 ${c.lapses} 次` : ""}`],
    ].filter(([, v]) => v);
    showSheet(h("div", { class: "rv-sheet2" },
      h("div", { class: "rv-sheet-head" },
        h("p", { class: "rv-cat2" }, h("i", { style: `background:${colorOf(card)}` }), h("b", {}, catOf(card)), card.leaf && h("span", {}, card.leaf)),
        h("h3", {}, card.reviewPrompt)),
      h("section", { class: "rv-ladder" },
        h("div", { class: "rv-ladder-top" }, h("h4", {}, "节奏"),
          h("span", {}, c?.grad ? "已毕业" : c?.due ? `下次 ${shortDay(c.due)} · ${R.dueText(c.due, today()).replace("见", "")}` : "新卡")),
        h("div", { class: "rv-steps" }, ...steps)),
      h("dl", {}, ...rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      h("div", { class: "rv-sheet-actions" },
        !c?.grad && h("button", { type: "button", onclick: async () => {
          if (await chooseDialog("这张卡以后不再出现在复习里，GAP 库里会标成已解决。", [{ label: "我已经会了", value: "ok", class: "primary" }, { label: "取消", value: null }]) !== "ok") return;
          log(R.known(progress, card.id, today())); save(); closeSheet();
          const n = R.next(progress, current, Date.now()); if (n < 0) renderDone(); else { current = n; render(); }
        } }, "我已经会了"),
        h("button", { type: "button", onclick: () => { closeSheet(); gapState.pending = card.id; showPage("gaps"); } }, "在 GAP 库里看"))));
  }

  // ---------- 翻完了：圆环、一句总结、接下来 7 天、回到 Iris ----------
  function renderDone() {
    const es = entries(), cards = new Set(es.map(e => e.id));
    const forgot = es.filter(e => e.kind !== "again" && e.res === "again").length;
    const t = today(), live = deck.filter(c => !c.reviewDuplicateOf && !c.solved && !progress.cards[c.id]?.grad);
    const fresh = live.filter(c => !progress.cards[c.id]).length;
    const week = Array.from({ length: 7 }, (_, i) => {
      const day = R.addDays(t, i + 1);
      const due = live.filter(c => { const d = progress.cards[c.id]?.due; return d && (i === 0 ? d <= day : d === day); }).length;
      return { n: due + (i === 0 ? Math.min(R.NEW_PER_DAY, fresh) : 0), label: "日一二三四五六"[new Date(day + "T00:00:00").getDay()] };
    });
    const max = Math.max(1, ...week.map(d => d.n));
    const top = $("#rv-top-count");
    if (top) top.textContent = "";
    stage.replaceChildren(h("div", { class: "rv-done2" },
      h("div", { class: "rv-ring", "aria-hidden": "true" }, icon(ICON.done, 2)),
      h("h2", {}, cards.size ? "今天复习完了" : "今天没有要复习的"),
      cards.size > 0 && h("p", {}, `${cards.size} 张${forgot ? ` · 还不熟 ${forgot} 张，都练过了` : ""}`),
      h("section", { class: "rv-week", "aria-label": "接下来 7 天" },
        h("div", { class: "rv-ladder-top" }, h("h4", {}, "接下来 7 天"), h("span", {}, `明天 ${week[0].n} 张`)),
        h("div", { class: "rv-week-bars" }, ...week.map((d, i) => h("div", { class: i ? "" : "now" },
          h("span", {}, String(d.n)), h("i", { style: `height:${Math.max(4, Math.round(d.n / max * 60))}px` }), h("small", {}, d.label))))),
      h("button", { type: "button", class: "rv-home", onclick: () => showPage("home") }, "回到 Iris")));
  }

  async function load() {
    const epoch = navigationEpoch;
    const warm = account && account === state.status.username && progress?.today?.day === today()
      && !!stage.querySelector(".rv-card2, .rv-done2");
    if (warm) {
      if (stage.querySelector(".rv-card2")) updateCount();
    } else stage.replaceChildren(h("p", { class: "empty" }, "正在加载…"));
    try {
      const [payload, remote] = await Promise.all([api("/api/review/grouped"), api("/api/review/progress").catch(() => ({ progress: null }))]);
      if (epoch !== navigationEpoch) return;
      const previous = warm ? entries()[current] : null;
      const sameDeck = warm && JSON.stringify(deck) === JSON.stringify(payload.cards);
      const previousSave = progress?.savedAt;
      const previousLength = entries().length;
      deck = payload.cards; byId = new Map(deck.map(c => [c.id, c])); account = payload.account;
      key = `saturn-review-v3:${account}`;
      let local, old;
      try { local = JSON.parse(localStorage.getItem(key)); } catch {}
      const v3 = [local, remote.progress].filter(p => p?.version === 3 && p.cards).sort((a, b) => (b.savedAt || "").localeCompare(a.savedAt || ""));
      if (v3.length) progress = v3[0];
      else { // 第一次用新版：从旧进度换过来（复习过的卡保留进度，没复习过的当新卡）
        try { old = JSON.parse(localStorage.getItem(`saturn-grouped-review-v2:${account}`)); } catch {}
        const v2 = [old, remote.progress].filter(p => p?.version === 2).sort((a, b) => (b.savedAt || "").localeCompare(a.savedAt || ""))[0];
        progress = R.migrate(v2, deck);
      }
      R.plan(progress, deck, today());
      const unchanged = sameDeck && progress.savedAt === previousSave && previousLength === entries().length;
      save();
      const next = R.next(progress, -1, Date.now());
      if (unchanged && (next < 0) === !!stage.querySelector(".rv-done2")) return;
      if (next < 0) return renderDone();
      const selected = entries()[current];
      if (!previous || previous.id !== selected?.id || previous.kind !== selected?.kind || previous.step !== selected?.step) current = next;
      render();
    } catch (err) {
      console.error(err);
      if (epoch === navigationEpoch && warm) toast(err.message, 4000);
      else if (epoch === navigationEpoch) stage.replaceChildren(h("button", { type: "button", onclick: load }, "复习加载失败，点此重试"));
    }
  }

  window.GroupedReview = { load };
})();
