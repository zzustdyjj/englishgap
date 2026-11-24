// 复习（2026-11-23 改版）：一次一张卡，只有问题，自己在心里想；点一下看答案。
// 只有一个「还不熟」：不点就算记得。左右划换卡（往左下一张，往右上一张），左边小横条是今天的队列（预览为主，点也能跳）。
// 排期在 core/review-v3.js：当天重练（隔开几张、约 1 分钟 → 约 10 分钟）+ 按天台阶（1、3、7、15、30、90 天，然后毕业）。
// 进度本机和服务器各存一份（用较新的），每次复习另记一条日志（/api/review/log），以后换更聪明的排期用。
(() => {
  const stage = $("#grouped-review-cards");
  for (const id of ["#grouped-review-progress", "#grouped-review-next", "#grouped-review-tabs"]) $(id).hidden = true;
  const R = ReviewV3;
  const calendar = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" });
  const WEEK = "日一二三四五六";
  let deck = [], byId = new Map(), progress, key, account, current = 0, pushTimer = 0;

  // 凌晨 4 点前还算前一天（和夜里整理用同一条分界线）
  function today() {
    const parts = Object.fromEntries(calendar.formatToParts(new Date(Date.now() - 4 * 3600e3)).map(p => [p.type, p.value]));
    return [parts.year, parts.month, parts.day].join("-");
  }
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

  // ---------- 左边小横条：今天的队列，按学的日子分组；重练的卡是空心的 ----------
  function rail() {
    const es = entries();
    const group = e => e.kind === "again" ? "again" : byId.get(e.id)?.learnedOn;
    const bars = es.map((e, i) => h("button", { type: "button", tabindex: "-1",
      class: ["rv-tick", e.res && "seen", i === current && "now", i && group(e) !== group(es[i - 1]) && "gap"].filter(Boolean).join(" "),
      style: `--c:${colorOf(byId.get(e.id) || {})}`, "aria-label": `第 ${i + 1} 张` }));
    const tip = h("div", { class: "rv-rail-tip", hidden: "" });
    const el = h("nav", { class: "rv-rail", "aria-label": "今天的队列" }, ...bars, tip);
    const at = y => {
      let best = 0, d = Infinity;
      bars.forEach((b, i) => { const r = b.getBoundingClientRect(), e = Math.abs(y - (r.top + r.height / 2)); if (e < d) { d = e; best = i; } });
      return best;
    };
    const showTip = i => {
      const e = es[i], g = group(e), same = es.filter(x => group(x) === g);
      tip.textContent = g === "again" ? "再来一次" : `${shortDay(g)} · 第 ${same.indexOf(e) + 1} 张 / 共 ${same.length} 张`;
      tip.style.top = (bars[i].offsetTop + bars[i].offsetHeight / 2) + "px";
      tip.hidden = false;
    };
    // 竖着拖 = 预览（浮出日期），松手跳过去；点一下 = 跳过去；往右横划交给外面拉出菜单
    let start = null, dragging = false;
    el.addEventListener("pointerdown", e => { if (e.isPrimary) start = { id: e.pointerId, x: e.clientX, y: e.clientY }; });
    el.addEventListener("pointermove", e => {
      if (!start || start.id !== e.pointerId) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!dragging) {
        if (Math.abs(dx) > 8 && Math.abs(dx) > Math.abs(dy)) { start = null; return; }
        if (Math.abs(dy) < 6) return;
        dragging = true; el.setPointerCapture(e.pointerId);
      }
      const i = at(e.clientY);
      if (!bars[i].classList.contains("peek")) { bars.forEach(b => b.classList.remove("peek")); bars[i].classList.add("peek"); haptic("tick"); }
      showTip(i);
    });
    el.addEventListener("pointerup", e => {
      if (!start) return;
      const i = at(e.clientY);
      start = null; dragging = false; tip.hidden = true;
      bars.forEach(b => b.classList.remove("peek"));
      if (i !== current) { current = i; render(); }
    });
    el.addEventListener("pointercancel", () => { start = null; dragging = false; tip.hidden = true; });
    return el;
  }

  // 同一段对话里的别的卡（拓展里折叠着）
  function siblings(card) {
    const ep = card.episode;
    if (!ep || ep.index == null) return [];
    return deck.filter(o => o.id !== card.id && !o.reviewDuplicateOf && o.learnedOn === card.learnedOn && o.episode?.index === ep.index);
  }

  // ---------- 一张卡 ----------
  // 没有卡片框：问题（衬线大字）→ 一小段细线 → 答案 → 拓展 → 当时的问题；ⓘ 在问题右边；底部左「还不熟」，右边写着划走会怎样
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
  function render() {
    const es = entries();
    if (!es.length) return renderDone();
    if (!es[current]) current = Math.max(0, R.next(progress, -1, Date.now()));
    if (current < 0 || !es[current]) return renderDone();
    const e = es[current], card = byId.get(e.id);
    const shown = e.shown || !!e.res;
    const top = $("#rv-top-count");
    if (top) top.replaceChildren(String(es.filter(x => x.res).length), h("span", {}, ` / ${es.length}`));

    const head = h("div", { class: "rv-head2" }, h("h2", { class: "rv-q" }, card.reviewPrompt),
      shown && h("button", { type: "button", class: "rv-info-btn", "aria-label": "这张卡的信息", onclick: () => openInfo(card) }, icon(ICON.info)));
    const parts = [head, card.audio && h("audio", { src: card.audio, controls: true, preload: "none" })];
    if (!shown) parts.push(h("button", { type: "button", class: "sr-only", onclick: () => reveal() }, "看答案"));
    else {
      parts.push(h("div", { class: "rv-rule", "aria-hidden": "true" }),
        h("section", { class: "rv-answer gap-library-content md" }, ...renderMarkdown(card.answer)));
      // 拓展：更正、截图、同一段对话里的别的卡（只列问题，点开看答案）
      const extra = [
        card.episode?.fix && h("p", {}, "更正：" + card.episode.fix),
        card.images?.length > 0 && h("div", { class: "rv-images" }, ...card.images.slice(0, 3).map(url =>
          h("button", { type: "button", onclick: (e) => openLightbox(url, e.currentTarget.querySelector("img")), "aria-label": "看大图" }, h("img", { src: url, alt: "", loading: "lazy" })))),
        ...siblings(card).map(o => h("details", { class: "rv-sib" }, h("summary", {}, o.reviewPrompt), h("div", { class: "gap-library-content md" }, ...renderMarkdown(o.answer)))),
      ].filter(Boolean);
      if (extra.length) parts.push(h("section", { class: "rv-sec" }, h("h3", {}, "拓展"), ...extra));
      if (card.asked?.length) parts.push(h("section", { class: "rv-sec" }, h("h3", {}, "当时的问题"), ...card.asked.map(t => h("p", {}, t))));
    }
    const cardEl = h("article", { class: `rv-card2${shown ? " revealed" : ""}` }, ...parts.filter(Boolean));
    swipe(cardEl);
    const again = e.res === "again";
    const actions = h("div", { class: "rv-foot" },
      shown && h("button", { type: "button", class: `rv-again2${again ? " on" : ""}`, disabled: again ? "" : null, onclick: () => markAgain() },
        icon(again ? ICON.done : ICON.again, again ? 2 : 1.8), "还不熟"),
      h("span", { class: "rv-grow" }),
      shown && h("button", { type: "button", class: "rv-next2", onclick: () => advance() }, icon(ICON.left), outcome(e)));
    stage.replaceChildren(rail(), h("div", { class: "rv-main" }, cardEl, actions));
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
      if (!ev.isPrimary || ev.target.closest("button, audio, a, summary")) return;
      start = { id: ev.pointerId, x: ev.clientX, y: ev.clientY };
    });
    el.addEventListener("pointercancel", () => { start = null; });
    el.addEventListener("pointerup", ev => {
      if (start?.id !== ev.pointerId) return;
      const dx = ev.clientX - start.x, dy = ev.clientY - start.y;
      start = null;
      if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.4) dx < 0 ? advance() : back();
      else if (Math.hypot(dx, dy) < 8 && !entries()[current]?.shown && !entries()[current]?.res) reveal(); // 点卡片任何地方都能看答案
    });
  }
  addEventListener("keydown", ev => {
    if (currentPage !== "grouped-review" || ev.target.closest?.("input, textarea") || !progress) return;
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
    stage.replaceChildren(h("p", { class: "empty" }, "正在加载…"));
    try {
      const [payload, remote] = await Promise.all([api("/api/review/grouped"), api("/api/review/progress").catch(() => ({ progress: null }))]);
      if (epoch !== navigationEpoch) return;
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
      save();
      current = Math.max(0, R.next(progress, -1, Date.now()));
      if (R.next(progress, -1, Date.now()) < 0) return renderDone();
      render();
    } catch (err) {
      console.error(err);
      if (epoch === navigationEpoch) stage.replaceChildren(h("button", { type: "button", onclick: load }, "复习加载失败，点此重试"));
    }
  }

  window.GroupedReview = { load };
})();
