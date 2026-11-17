(() => {
  const cards = $("#grouped-review-cards");
  const tabs = $("#grouped-review-tabs");
  const status = $("#grouped-review-progress");
  const next = $("#grouped-review-next");
  const calendar = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" });
  let deck, progress, key, day;

  function today() {
    const parts = Object.fromEntries(calendar.formatToParts(new Date()).map(part => [part.type, part.value]));
    return [parts.year, parts.month, parts.day].join("-");
  }

  function save() {
    try { localStorage.setItem(key, JSON.stringify(progress)); }
    catch { return false; }
    return true;
  }

  function dates() {
    const groups = new Map();
    for (const item of progress.batch?.items || []) {
      if (!groups.has(item.learnedOn)) groups.set(item.learnedOn, []);
      groups.get(item.learnedOn).push(item);
    }
    return groups;
  }

  function refreshStatus() {
    const groups = dates();
    for (const button of tabs.children) {
      const items = groups.get(button.dataset.day);
      const finished = items.every(item => item.revealedOn);
      button.lastElementChild.hidden = !finished;
      button.setAttribute("aria-label", button.firstChild.textContent + (finished ? "，已翻完" : ""));
    }
    const items = groups.get(day) || [];
    const done = GapReview.complete(progress.batch);
    status.hidden = !items.length;
    status.textContent = done ? "本批已翻完" : `已翻 ${items.filter(item => item.revealedOn).length} / ${items.length}`;
    next.hidden = !done || !GapReview.canAdvance(progress, deck, today());
  }

  function reviewCard(item, card) {
    const answer = h("section", { class: "grouped-review-answer gap-library-content md" }, ...renderMarkdown(card.answer));
    const images = card.images.map(url => h("img", { src: url, alt: "原对话图片", loading: "lazy" }));
    const audio = card.audio ? h("audio", { src: card.audio, controls: true, preload: "none" }) : null;
    const remember = h("button", { type: "button", onclick: () => rate("remember") }, "← 记得");
    const forgot = h("button", { type: "button", onclick: () => rate("forgot") }, "还不熟 →");
    const actions = h("div", { class: "grouped-review-actions" }, remember, forgot);
    const question = h("button", { type: "button", class: "grouped-review-question", onclick: () => {
      if (GapReview.reveal(progress, item.id, today())) update();
    } }, card.reviewPrompt, h("small", {}, "点开答案"));
    const element = h("article", { class: "grouped-review-card", "data-gap-review-id": item.id },
      question, audio, images.length ? h("div", { class: "grouped-review-images" }, ...images) : null, answer, actions);
    function render() {
      answer.hidden = actions.hidden = !item.revealedOn;
      question.lastElementChild.hidden = Boolean(item.revealedOn);
      question.setAttribute("aria-expanded", String(Boolean(item.revealedOn)));
      remember.setAttribute("aria-pressed", String(item.rating === "remember"));
      forgot.setAttribute("aria-pressed", String(item.rating === "forgot"));
    }
    function update() {
      const persisted = save();
      render();
      refreshStatus();
      if (!persisted) status.textContent = "当前设备无法保存进度";
    }
    function rate(value) {
      if (GapReview.rate(progress, item.id, value)) { update(); haptic("tick"); }
    }
    let pointer;
    element.addEventListener("pointerdown", event => {
      if (!item.revealedOn || !event.isPrimary || event.button !== 0 || event.target.closest("button, audio, a")) return;
      pointer = { id: event.pointerId, x: event.clientX, y: event.clientY };
      element.setPointerCapture(event.pointerId);
    });
    element.addEventListener("pointercancel", () => { pointer = null; });
    element.addEventListener("pointerup", event => {
      if (pointer?.id !== event.pointerId) return;
      const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y;
      pointer = null;
      if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.4) rate(dx < 0 ? "remember" : "forgot");
    });
    render();
    return element;
  }

  function display() {
    const groups = dates();
    const batch = progress.batch;
    const byId = new Map(deck.map(card => [card.id, card]));
    day = groups.has(batch?.selectedDay) ? batch.selectedDay :
      [...groups].find(([, items]) => items.some(item => !item.revealedOn))?.[0] || groups.keys().next().value;
    tabs.replaceChildren(...[...groups.keys()].map(date => h("button", { type: "button", "data-day": date,
      "aria-pressed": String(date === day), onclick: () => {
        if (day === date) return;
        batch.selectedDay = date;
        save();
        display();
        window.scrollTo(0, 0);
      } }, `${Number(date.slice(5, 7))}/${Number(date.slice(8, 10))}`, h("span", { "aria-hidden": "true" }, " ✓"))));
    tabs.hidden = !groups.size;
    cards.replaceChildren(...(groups.get(day) || []).map(item => reviewCard(item, byId.get(item.id))));
    if (!day) cards.append(h("p", { class: "empty" }, "今天没有到期的 GAP。"));
    refreshStatus();
  }

  async function load() {
    const epoch = navigationEpoch;
    cards.replaceChildren(h("p", { class: "empty" }, "正在加载…"));
    status.hidden = tabs.hidden = next.hidden = true;
    try {
      const payload = await api("/api/review/grouped");
      if (epoch !== navigationEpoch) return;
      deck = payload.cards;
      key = `saturn-grouped-review-v2:${payload.account}`;
      let saved;
      try { saved = JSON.parse(localStorage.getItem(key)); } catch {}
      progress = saved?.version === 2 && saved.startedOn && saved.plans &&
        (!saved.batch || Array.isArray(saved.batch.items)) ? saved : GapReview.createState(today());
      GapReview.prepare(progress, deck, today());
      save();
      display();
    } catch {
      if (epoch === navigationEpoch) cards.replaceChildren(h("button", { type: "button", onclick: load }, "复习加载失败，点此重试"));
    }
  }

  next.addEventListener("click", () => {
    if (!GapReview.canAdvance(progress, deck, today())) return;
    GapReview.prepare(progress, deck, today(), true);
    save();
    display();
    window.scrollTo(0, 0);
  });
  $("#gap-review-open").addEventListener("click", () => showPage("grouped-review"));
  window.GroupedReview = { load };
})();
