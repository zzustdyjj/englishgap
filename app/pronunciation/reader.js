(() => {
  const base = "/api/pronunciation";
  const style = document.createElement("link");
  style.rel = "stylesheet";
  style.href = base + "/reader.css";
  document.head.append(style);
  const nav = h("button", {class: "nav-item", type: "button", "data-page": "pronunciation",
    onclick: () => showPage("pronunciation")});
  nav.innerHTML = '<svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/></svg><span class="nav-label">发音</span>';
  document.querySelector('.drawer-nav [data-page="materials"]').before(nav);
  const page = h("section", {id: "page-pronunciation", class: "page hidden"});
  document.querySelector("#page-grouped-review").before(page);
  let course, lesson, tab = "today", mode = "read", line = 0, translate = false, hint = false;
  let active = null, timer = null, waiting = false, leaveSpace = true, message = "", loadId = 0;
  const button = (label, fn, extra = {}) => h("button", {type:"button", onclick:fn, ...extra}, label);

  function stop() {
    clearTimeout(timer);
    timer = null;
    waiting = false;
    if (active) {
      const {audio} = active;
      active = null;
      audio.onended = audio.onerror = null;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
  }
  function leave() { stop(); loadId++; }
  new MutationObserver(() => { if (page.classList.contains("hidden")) leave(); })
    .observe(page, {attributes:true, attributeFilter:["class"]});
  window.addEventListener("pagehide", leave);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && !page.classList.contains("hidden")) { stop(); draw(); }
  });

  function select(id, view) {
    stop();
    lesson = course.lessons.find(item => item.id === id);
    tab = view; mode = "read"; line = 0; hint = false; translate = false; message = "";
    draw();
  }
  function practice(i) {
    stop(); line = i; mode = "practice"; hint = false; message = ""; draw();
  }
  function play(part, rate) {
    const same = active && active.part === part && active.rate === rate;
    stop(); message = "";
    if (same) { draw(); return; }
    window.Listen?.pause();
    stopPlayback();
    const audio = new Audio(base + "/audio/" + lesson.id + "/" + part);
    audio.preservesPitch = true;
    audio.playbackRate = rate;
    const item = active = {part, rate, audio, loading:true};
    const fail = () => {
      if (active !== item) return;
      stop(); message = "音频加载失败，再点一次即可重试。"; draw();
    };
    audio.onerror = fail;
    audio.onended = () => {
      if (active !== item) return;
      const ms = 1000 * audio.duration / rate;
      stop();
      if (part !== "full" && leaveSpace && Number.isFinite(ms)) {
        waiting = true;
        timer = setTimeout(() => {
          waiting = false; message = line + 1 === lesson.lines.length ? "可以再听一次，或回到全文。" : "可以再听一次，或练下一句。"; draw();
        }, ms);
      }
      draw();
    };
    draw();
    audio.play().then(() => { if (active === item) { item.loading = false; draw(); } }).catch(fail);
  }

  function audioButtons(part) {
    return h("div", {class:"pn-audio"}, ...[1, .75].map(rate => {
      const on = active?.part === part && active.rate === rate;
      const title = rate === 1 ? (part === "full" ? "听全文" : "听这句") : "0.75×";
      return button(on ? (active.loading ? "加载中…" : "■ 停止") : (rate === 1 ? "▶  " : "") + title,
        () => play(part, rate), {class: rate === 1 ? "pn-primary" : "", "aria-label":on ? "停止播放" : title, "aria-pressed":String(!!on)});
    }));
  }
  function translation() {
    return button(translate ? "收起中文" : "看中文", () => { translate = !translate; draw(); }, {"aria-expanded":String(translate)});
  }
  function title() {
    return h("header", {class:"pn-title"}, h("div", {class:"pn-meta"}, lesson.skill), h("h2", {}, lesson.title));
  }
  function passage() {
    const body = h("div", {class:"pn-passage"});
    lesson.lines.forEach((r,i) => {
      body.append(button(r.en, () => practice(i), {class:"pn-sentence", lang:"en"}));
      if (translate) body.append(h("p", {class:"pn-zh"}, r.zh));
    });
    return [title(), h("div", {class:"pn-actions"}, audioButtons("full"), button("逐句跟读", () => practice(0)), translation()), body];
  }
  function drill() {
    const row = lesson.lines[line];
    const sentence = h("p", {class:"pn-focus", lang:"en"});
    if (row.target && row.en.includes(row.target)) {
      const pos = row.en.indexOf(row.target);
      sentence.append(row.en.slice(0,pos), button(row.target, () => { hint = !hint; draw(); },
        {class:"pn-mark", "aria-expanded":String(hint)}), row.en.slice(pos+row.target.length));
    } else { sentence.textContent = row.en; }
    const toggle = h("input", {type:"checkbox"});
    toggle.checked = leaveSpace;
    toggle.onchange = () => { leaveSpace = toggle.checked; if (!leaveSpace && waiting) { stop(); draw(); } };
    return [h("div", {class:"pn-bar"}, button("‹ 全文", () => { stop(); mode = "read"; message = ""; draw(); }),
        h("span", {}, (line+1)+" / "+lesson.lines.length)), title(), sentence,
      hint && row.note ? h("p", {class:"pn-hint"}, row.note) : null,
      translate ? h("p", {class:"pn-zh"}, row.zh) : null,
      h("div", {class:"pn-actions"}, audioButtons(line), translation()),
      h("label", {class:"pn-gap"}, toggle, "听完留出跟读时间"),
      h("div", {class:"pn-step"}, button("上一句", () => practice(line-1), {disabled:line===0}),
        line === lesson.lines.length-1 ? button("回到全文", () => { stop(); mode="read"; message=""; draw(); }) :
        button("下一句 →", () => practice(line+1)))];
  }
  function changeTab(next) {
    stop(); message = ""; hint = false; tab = next; mode = "read";
    if (next === "today") { select(course.today.id,next); return; }
    draw();
  }
  function draw() {
    if (!course || !lesson) return;
    const tabs = h("nav", {class:"pn-tabs","aria-label":"发音材料"}, ...[["today","今日"],["archive","往期"],["skills","按技巧找"]].map(
      ([id,label]) => button(label, () => changeTab(id), {"aria-pressed":String(id===tab)})));
    let items;
    if (tab === "skills" || tab === "archive") {
      const list = tab === "skills" ? course.lessons.map(x => ({id:x.id,label:x.skill})) :
        course.archive.map(x => ({id:x.id,label:x.day.slice(5)}));
      items = [h("h2", {}, tab === "skills" ? "按技巧找" : "往期材料"), ...list.map(x => {
        const entry = course.lessons.find(v=>v.id===x.id);
        return button(h("span", {}, h("small", {}, x.label), entry.title), () => select(x.id, tab+"-detail"), {class:"pn-entry"});
      })];
      if (!list.length) items.push(h("p", {class:"pn-zh"}, "今天是第一篇。七篇材料都可以从「按技巧找」打开。"));
    } else {
      items = mode === "practice" ? drill() : passage();
      if (tab.endsWith("-detail")) {
        const parent = tab.split("-")[0];
        items.unshift(button(parent==="skills" ? "‹ 按技巧找" : "‹ 往期", () => changeTab(parent), {class:"pn-return"}));
      } else if (mode === "read") items.unshift(h("time", {class:"pn-date",datetime:course.today.day},course.today.day.replaceAll("-"," / ")));
    }
    page.replaceChildren(tabs, ...items.filter(Boolean), h("p",{role:"status",class:"pn-status"}, waiting ? "轮到你，照刚才的节奏读一遍。" : message));
  }
  async function load() {
    const id = ++loadId;
    if (state.awake) sleepIris();
    stopPlayback(); window.Listen?.pause();
    page.textContent = "正在打开发音材料…";
    try {
      const data = await api(base+"/course");
      if (id !== loadId || page.classList.contains("hidden")) return;
      course=data;
      select(course.today.id,"today");
    } catch {
      if (id === loadId) page.replaceChildren(button("加载失败 · 重试", load));
    }
  }
  PAGES.pronunciation = {title:"发音",load};
})();
