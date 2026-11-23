// 复习：一次一张卡。先只露标题（中→英 的卡用中文问，开口说英文；英→中 的卡用英文问，说出意思），
// 点一下看内容——打开了就算复习过。「还不熟 / 记得」可选；左划下一张，点左边的小横条跳到任意一张。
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

  const WEEK = "日一二三四五六";
  const daysBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000);
  function dayText(day, now = today()) {
    const n = daysBetween(day, now);
    const ago = n <= 0 ? "今天" : n === 1 ? "昨天" : `${n} 天前`;
    return `${shortDay(day)} 周${WEEK[new Date(day + "T00:00:00").getDay()]} · ${ago}`;
  }
  function dueText(plan) {
    if (!plan) return "";
    const due = plan.rescue && plan.rescue < plan.regular ? plan.rescue : plan.regular;
    const n = daysBetween(today(), due);
    return `${shortDay(due)}（${n <= 0 ? "今天" : n === 1 ? "明天" : `${n} 天后`}）`;
  }
  const catOf = card => LEGACY_CATEGORY[card.category] || card.category;
  const colorOf = card => CAT_COLORS[catOf(card)] || "#8c8590";

  // 左边一排小横条：一张卡一条，颜色是类别，亮 = 还没看，暗 = 看过了，长一点的是当前这张。点或上下拖着选
  function rail(list) {
    const bars = list.map((item, i) => h("button", { type: "button", class: `rv-tick${item.revealedOn ? " seen" : ""}${i === current ? " now" : ""}`,
      style: `--c:${colorOf(byId.get(item.id))}`, "aria-label": `第 ${i + 1} 张${item.revealedOn ? "（看过了）" : ""}` }));
    const el = h("nav", { class: "rv-rail", "aria-label": "这一批的卡" }, ...bars);
    let dragging = false;
    const pick = y => {
      let best = 0, d = Infinity;
      bars.forEach((b, i) => { const r = b.getBoundingClientRect(), e = Math.abs(y - (r.top + r.height / 2)); if (e < d) { d = e; best = i; } });
      if (best === current) return;
      current = best; haptic("tick");
      // 拖动中只换高亮和卡片，不重建横条（不然手指底下的元素没了）
      bars.forEach((b, i) => b.classList.toggle("now", i === best));
      renderCard(items());
    };
    // 横条贴着左边缘：竖着拖 = 选卡，点一下 = 跳到那张，往右横划 = 交给外面拉出菜单
    let start = null;
    el.addEventListener("pointerdown", e => { if (e.isPrimary) start = { id: e.pointerId, x: e.clientX, y: e.clientY }; });
    el.addEventListener("pointermove", e => {
      if (!start || start.id !== e.pointerId) return;
      const dx = e.clientX - start.x, dy = e.clientY - start.y;
      if (!dragging) {
        if (Math.abs(dx) > 8 && Math.abs(dx) > Math.abs(dy)) { start = null; return; }
        if (Math.abs(dy) < 6) return;
        dragging = true; el.setPointerCapture(e.pointerId);
      }
      pick(e.clientY);
    });
    el.addEventListener("pointerup", e => { if (start && !dragging) pick(e.clientY); start = null; dragging = false; });
    el.addEventListener("pointercancel", () => { start = null; dragging = false; });
    return el;
  }

  // 同一段对话里的别的卡：拓展里折叠着，点开看
  function siblings(card) {
    const ep = card.episode;
    if (!ep || ep.index == null) return [];
    return deck.filter(other => other.id !== card.id && !other.reviewDuplicateOf && other.learnedOn === card.learnedOn
      && other.episode?.index === ep.index);
  }

  function render() {
    const list = items();
    if (!list.length) return renderDone(0);
    if (current >= list.length) current = list.findIndex(item => !item.revealedOn);
    if (current < 0) return renderDone(list.length);
    stage.replaceChildren(rail(list), h("div", { class: "rv-main" }));
    renderCard(list);
  }

  function renderCard(list) {
    const item = list[current];
    const card = byId.get(item.id);
    const revealed = Boolean(item.revealedOn);
    const category = catOf(card);
    const title = h("h2", { class: "rv-q" }, card.reviewPrompt);
    const audio = card.audio && h("audio", { src: card.audio, controls: true, preload: "none" });
    let body;
    if (!revealed) {
      body = h("button", { type: "button", class: "rv-reveal", onclick: () => reveal(item) }, "点一下，看内容");
    } else {
      const answer = h("section", { class: "rv-answer gap-library-content md" }, ...renderMarkdown(card.answer));
      // 拓展：不是必须复习的，顺手看看
      const sibs = siblings(card);
      const extra = [
        card.episode?.fix && h("p", { class: "gl-fix" }, "更正：" + card.episode.fix),
        card.images.length > 0 && h("div", { class: "rv-images" }, ...card.images.slice(0, 3).map(url =>
          h("button", { type: "button", onclick: () => openLightbox(url), "aria-label": "看大图" }, h("img", { src: url, alt: "", loading: "lazy" })))),
        sibs.length > 0 && h("div", { class: "rv-sibs" }, h("p", { class: "rv-sub" }, "同一段对话里还有"),
          ...sibs.map(other => h("details", { class: "rv-sib" }, h("summary", {}, other.reviewPrompt),
            h("div", { class: "gap-library-content md" }, ...renderMarkdown(other.answer))))),
      ].filter(Boolean);
      const reviews = (card.reviewCount || 0) + (progress.reviews?.[card.id] || 0);
      const info = [
        ["类别", [category, card.leaf].filter(Boolean).join(" · ")],
        ["方向", card.direction],
        ["卡片", card.role === "side" || card.role === "error" ? "伴随卡" : card.role === "main" ? "主卡" : ""],
        ["学的", dayText(card.learnedOn)],
        ["复习", reviews ? `${reviews} 次` : ""],
        ["下次", dueText(progress.plans[card.id])],
        ["那段对话", card.episode?.intent],
      ].filter(([, v]) => v);
      body = h("div", { class: "rv-body" }, answer,
        extra.length > 0 && h("section", { class: "rv-extra" }, h("h3", {}, "拓展"), ...extra),
        h("section", { class: "rv-info" }, h("h3", {}, "信息"),
          h("dl", {}, ...info.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]))));
    }
    const cardEl = h("article", { class: `rv-card${revealed ? " revealed" : ""}`, style: `--c:${colorOf(card)}` },
      h("div", { class: "rv-head" }, h("span", { class: "rv-cat" }, h("i"), category), h("span", { class: "rv-count" }, `${current + 1} / ${list.length}`)),
      title, audio, body);
    swipe(cardEl);
    // 下面一排：还不熟 / 记得 可选（点了就记下、到下一张），不点也行，直接「下一张」
    const rateBtn = (value, label) => h("button", { type: "button", class: `rv-rate${item.rating === value ? " on" : ""}`,
      disabled: revealed ? null : "", onclick: () => rate(item, value) }, label);
    const actions = h("div", { class: "rv-actions" },
      h("div", { class: "rv-rates", role: "group", "aria-label": "可选：记一下熟不熟" }, rateBtn("forgot", "还不熟"), rateBtn("remember", "记得")),
      h("button", { type: "button", class: "rv-next", onclick: () => go(current + 1) }, current + 1 < list.length ? "下一张 ›" : "完成"));
    stage.querySelector(".rv-main").replaceChildren(cardEl, actions);
  }

  function go(index) {
    const list = items();
    if (index >= list.length) { // 翻到底：还有没看的就回到第一张没看的，都看完了就收尾
      const left = list.findIndex(item => !item.revealedOn);
      if (left < 0) return renderDone(list.length);
      index = left;
    }
    current = Math.max(0, index);
    render();
    window.scrollTo(0, 0);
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
        GapReview.prepare(progress, deck, today(), true); save(); go(0);
      } }, "再来一批")));
  }

  function reveal(item) {
    if (!GapReview.reveal(progress, item.id, today())) return;
    (progress.reviews ||= {})[item.id] = (progress.reviews[item.id] || 0) + 1; // 打开了内容就算复习过一次
    haptic("tick");
    save();
    render();
  }

  function rate(item, value) {
    if (!item.revealedOn) return;
    if (item.rating !== value) GapReview.rate(progress, item.id, value);
    haptic("tick");
    save();
    setTimeout(() => go(current + 1), 180);
  }

  // 卡片上往左划：下一张（往右划和别的页面一样拉出菜单；回上一张点左边的小横条）
  function swipe(element) {
    let start;
    element.addEventListener("pointerdown", event => {
      if (!event.isPrimary || event.target.closest("button, audio, a, summary")) return;
      start = { id: event.pointerId, x: event.clientX, y: event.clientY };
    });
    element.addEventListener("pointercancel", () => { start = null; });
    element.addEventListener("pointerup", event => {
      if (start?.id !== event.pointerId) return;
      const dx = event.clientX - start.x, dy = event.clientY - start.y;
      start = null;
      if (dx <= -48 && Math.abs(dx) > Math.abs(dy) * 1.4) go(current + 1);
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
      current = Math.max(0, items().findIndex(item => !item.revealedOn));
      render();
    } catch {
      if (epoch === navigationEpoch) stage.replaceChildren(h("button", { type: "button", onclick: load }, "复习加载失败，点此重试"));
    }
  }

  window.GroupedReview = { load };
})();
