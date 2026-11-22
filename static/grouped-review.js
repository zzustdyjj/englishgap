// 复习：一次一张卡。先想（中→英 的卡用中文问，开口说英文；英→中 的卡用英文问，说出意思），
// 点“看答案”，再选“还不熟 / 记得”（也可以左滑记得、右滑还不熟），自动到下一张。
// 排期仍由 core/review-engine.js 决定（第 1、3、7、15、30 天）；进度存服务器，换设备接着复习。
(() => {
  const stage = $("#grouped-review-cards");
  for (const id of ["#grouped-review-progress", "#grouped-review-next", "#grouped-review-tabs"]) $(id).hidden = true;
  const calendar = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" });
  const ROLE_ORDER = { main: 0, side: 1, error: 2 };
  let deck, byId, progress, key, current = 0, pushTimer = 0;

  function today() {
    const parts = Object.fromEntries(calendar.formatToParts(new Date()).map(part => [part.type, part.value]));
    return [parts.year, parts.month, parts.day].join("-");
  }

  function save() {
    progress.savedAt = new Date().toISOString();
    let ok = true;
    try { localStorage.setItem(key, JSON.stringify(progress)); } catch { ok = false; }
    clearTimeout(pushTimer);
    pushTimer = setTimeout(() => api("/api/review/progress", jsonBody("PUT", { progress }))
      .catch(() => {}), 600);
    return ok;
  }

  // 本批要翻的卡：最近学的在前；同一天里同一段对话的主卡、伴随卡、说错卡连着出
  function items() {
    const list = (progress.batch?.items || []).filter(item => byId.has(item.id));
    const card = item => byId.get(item.id);
    return list.sort((a, b) => b.learnedOn.localeCompare(a.learnedOn)
      || (card(a).episode?.index ?? 999) - (card(b).episode?.index ?? 999)
      || (ROLE_ORDER[card(a).role] ?? 0) - (ROLE_ORDER[card(b).role] ?? 0) || a.id - b.id);
  }

  function shortDay(day) {
    return `${Number(day.slice(5, 7))}/${Number(day.slice(8, 10))}`;
  }

  function render() {
    const list = items();
    if (!list.length) return renderDone(0);
    if (current >= list.length) current = list.findIndex(item => !item.revealedOn);
    if (current < 0) return renderDone(list.length);
    const item = list[current];
    const card = byId.get(item.id);
    const done = list.filter(entry => entry.revealedOn).length;
    const revealed = Boolean(item.revealedOn);
    const category = LEGACY_CATEGORY[card.category] || card.category;
    const role = card.role === "error" ? "说错" : card.role === "side" ? "伴随" : "";
    const meta = h("div", { class: "rv-meta" },
      category && h("span", { class: "rv-cat" }, h("i", { style: `background:${CAT_COLORS[category] || "#8c8590"}` }), category),
      card.direction && h("span", { class: "gl-dir" }, card.direction),
      role && h("span", { class: `gl-role${role === "说错" ? " error" : ""}` }, role),
      h("span", { class: "rv-day" }, `${shortDay(card.learnedOn)} 学的`));
    const media = [
      card.audio && h("audio", { src: card.audio, controls: true, preload: "none" }),
      card.images.length > 0 && h("div", { class: "rv-images" }, ...card.images.slice(0, 3).map(url =>
        h("button", { type: "button", onclick: () => openLightbox(url), "aria-label": "看大图" }, h("img", { src: url, alt: "", loading: "lazy" })))),
    ];
    const answer = revealed && h("section", { class: "rv-answer gap-library-content md" }, ...renderMarkdown(card.answer),
      card.episode?.fix && h("p", { class: "gl-fix" }, "更正：" + card.episode.fix));
    const hint = card.direction === "中→英" ? "先开口用英文说一遍，再看答案" : card.direction === "英→中" ? "先说出它的意思，再看答案" : "先想一想，再看答案";
    const actions = revealed
      ? h("div", { class: "rv-actions two" },
          h("button", { type: "button", class: `rv-btn${item.rating === "forgot" ? " on" : ""}`, onclick: () => rate(item, "forgot") }, "还不熟"),
          h("button", { type: "button", class: `rv-btn primary${item.rating === "remember" ? " on" : ""}`, onclick: () => rate(item, "remember") }, "记得"))
      : h("div", { class: "rv-actions" }, h("button", { type: "button", class: "rv-btn primary", onclick: () => reveal(item) }, "看答案"));
    const cardEl = h("article", { class: `rv-card${revealed ? " revealed" : ""}` }, meta,
      h("h2", { class: "rv-q" }, card.reviewPrompt), ...media.filter(Boolean),
      revealed ? answer : h("p", { class: "rv-hint" }, hint));
    swipe(cardEl, item);
    stage.replaceChildren(
      h("div", { class: "rv-top" },
        h("button", { type: "button", class: "rv-back", disabled: current === 0 ? "" : null, "aria-label": "上一张",
          onclick: () => { current = Math.max(0, current - 1); render(); } }, "‹"),
        h("div", { class: "rv-bar", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(list.length), "aria-valuenow": String(done) },
          h("i", { style: `width:${(done / list.length) * 100}%` })),
        h("span", { class: "rv-count" }, `${Math.min(current + 1, list.length)} / ${list.length}`)),
      cardEl, actions);
  }

  function renderDone(total) {
    const list = items();
    const remembered = list.filter(item => item.rating === "remember").length;
    const more = deck && GapReview.canAdvance(progress, deck, today());
    stage.replaceChildren(h("div", { class: "rv-done" },
      h("div", { class: "rv-check", "aria-hidden": "true" }, "✓"),
      h("h2", {}, total ? "这一批翻完了" : "今天没有要复习的"),
      h("p", {}, total ? `${total} 张，记得 ${remembered} 张。没记住的明天会再出现。` : "到期的卡会在这里出现。"),
      more && h("button", { type: "button", class: "rv-btn primary", onclick: () => {
        GapReview.prepare(progress, deck, today(), true); save(); current = 0; render();
      } }, "再来一批")));
  }

  function reveal(item) {
    if (!GapReview.reveal(progress, item.id, today())) return;
    haptic("tick");
    save();
    render();
  }

  function rate(item, value) {
    if (!item.revealedOn) return;
    if (item.rating !== value) GapReview.rate(progress, item.id, value);
    haptic("tick");
    save();
    current += 1;
    render();
  }

  function swipe(element, item) {
    let start;
    element.addEventListener("pointerdown", event => {
      if (!item.revealedOn || !event.isPrimary || event.target.closest("button, audio, a")) return;
      start = { id: event.pointerId, x: event.clientX, y: event.clientY };
    });
    element.addEventListener("pointercancel", () => { start = null; });
    element.addEventListener("pointerup", event => {
      if (start?.id !== event.pointerId) return;
      const dx = event.clientX - start.x, dy = event.clientY - start.y;
      start = null;
      if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.4) rate(item, dx < 0 ? "remember" : "forgot");
    });
  }

  function valid(state) {
    return state?.version === 2 && state.startedOn && state.plans && (!state.batch || Array.isArray(state.batch.items));
  }

  async function load() {
    const epoch = navigationEpoch;
    stage.replaceChildren(h("p", { class: "empty" }, "正在加载…"));
    try {
      const [payload, remote] = await Promise.all([api("/api/review/grouped"),
        api("/api/review/progress").catch(() => ({ progress: null }))]);
      if (epoch !== navigationEpoch) return;
      deck = payload.cards;
      byId = new Map(deck.map(card => [card.id, card]));
      key = `saturn-grouped-review-v2:${payload.account}`;
      let local;
      try { local = JSON.parse(localStorage.getItem(key)); } catch {}
      // 本机和服务器各存一份：用较新的那份
      const candidates = [local, remote.progress].filter(valid);
      candidates.sort((a, b) => (b.savedAt || "").localeCompare(a.savedAt || ""));
      progress = candidates[0] || GapReview.createState(today());
      GapReview.prepare(progress, deck, today());
      save();
      current = 0;
      render();
    } catch {
      if (epoch === navigationEpoch) stage.replaceChildren(h("button", { type: "button", onclick: load }, "复习加载失败，点此重试"));
    }
  }

  window.GroupedReview = { load };
})();
