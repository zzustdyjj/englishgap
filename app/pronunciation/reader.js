(() => {
  const base = "/api/pronunciation";
  const storageKey = "pronunciation.bigshot.first001.v1";
  const style = h("link", {rel:"stylesheet", href:base + "/reader.css?v=3"});
  document.head.append(style);
  const nav = h("button", {class:"nav-item", type:"button", "data-page":"pronunciation",
    onclick:() => showPage("pronunciation")});
  nav.innerHTML = '<svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/></svg><span class="nav-label">发音</span>';
  document.querySelector('.drawer-nav [data-page="materials"]').before(nav);
  const page = h("section", {id:"page-pronunciation", class:"page hidden"});
  document.querySelector("#page-grouped-review").before(page);
  let groups, group, video, stage, list, more, count, request = 0;
  let today, audio, activeButton, drills, poll;
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(storageKey)) || {}; } catch {}
  const button = (label, click, attrs = {}) => h("button", {type:"button", onclick:click, ...attrs}, label);
  const time = seconds => Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2,"0");
  const picture = (v, width) => h("img", {src:v.cover + "@" + width + "w.webp",
    alt:"", loading:width > 200 ? "eager" : "lazy", referrerpolicy:"no-referrer"});
  function remember() {
    saved.level = group.level;
    saved[group.level] = video.bvid;
    try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch {}
  }
  function play() {
    stopDemo();
    stage.replaceChildren(h("iframe", {
      src:"https://player.bilibili.com/player.html?bvid=" + video.bvid + "&p=1&autoplay=1&danmaku=0",
      title:video.title, allow:"autoplay; fullscreen; picture-in-picture", allowfullscreen:""
    }));
  }
  function poster() {
    stage.replaceChildren(button([picture(video, 960), h("span",{class:"pn-play","aria-hidden":"true"},"▶")],
      play, {class:"pn-poster","aria-label":"播放 " + video.title}));
  }
  function selectVideo(v, row) {
    video = v;
    remember();
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    row.setAttribute("aria-current","true");
    updateCaption();
    play();
    showPrepared(v);
    stage.scrollIntoView({block:"nearest"});
  }
  function stopDemo() {
    if (audio) {
      audio.onended = audio.onerror = null;
      audio.pause();
      audio = null;
    }
    if (activeButton) {
      activeButton.textContent = "▶";
      activeButton.setAttribute("aria-pressed","false");
      activeButton = null;
    }
  }
  function renderLines(lines, waiting = false) {
    drills.replaceChildren();
    if (!lines.length && !waiting) return;
    drills.append(h("h4",{},"逐句跟读"));
    if (!lines.length) {
      drills.append(h("p",{class:"pn-notice"},"示范音频准备中，可以先看原片。"));
      return;
    }
    for (const line of lines) {
      const btn = button("▶", () => {
        const wasPlaying = activeButton === btn;
        stopDemo();
        if (wasPlaying) return;
        if (stage.querySelector("iframe")) poster();
        const current = audio = new Audio(line.audio);
        activeButton = btn;
        btn.textContent = "■";
        btn.setAttribute("aria-pressed","true");
        current.onended = stopDemo;
        const fail = () => {
          if (audio !== current) return;
          stopDemo(); toast("示范音频加载失败，请重试");
        };
        current.onerror = fail;
        current.play().catch(fail);
      }, {class:"pn-demo","aria-label":"播放示范 " + line.text,"aria-pressed":"false"});
      drills.append(h("div",{class:"pn-line"},h("span",{lang:"en"},line.text),btn));
    }
  }
  async function showPrepared(v) {
    const id = ++request;
    renderLines([]);
    try {
      const data = await api(base + "/prepared/" + v.bvid);
      if (id === request) renderLines(data.lines);
    } catch {
      if (id === request) drills.append(button("跟读内容加载失败，重试", () => showPrepared(v)));
    }
  }
  function playerNodes() {
    stage = h("div",{class:"pn-stage"});
    return [stage, h("div",{class:"pn-byline"}, h("span",{},"BigShot英语"),
      h("a",{class:"pn-source", target:"_blank", rel:"noopener noreferrer"}, "B 站原片 ↗")),
      h("h3",{class:"pn-current"})];
  }
  function showToday() {
    leave();
    video = today.video;
    drills = h("section",{class:"pn-drills"});
    page.replaceChildren(h("h2",{},"每天五分钟"),h("div",{class:"pn-today-bar"},
      h("span",{},today.day.slice(5).replace("-"," / ") + " · " + today.level),
      button("浏览合集 ›", browse)), ...playerNodes(), drills);
    poster(); updateCaption(); renderLines(today.lines, true);
    const id = request;
    if (!today.lines.length) {
      const refresh = async () => {
        try {
          const fresh = await api(base + "/today");
          if (request !== id) return;
          if (fresh.day !== today.day) { today = fresh; showToday(); return; }
          today = fresh;
          if (today.lines.length) { renderLines(today.lines); return; }
        } catch {}
        if (request === id) poll = setTimeout(refresh, 60000);
      };
      poll = setTimeout(refresh, 60000);
    }
  }
  async function browse() {
    const id = ++request;
    try {
      const data = groups || await api(base + "/videos");
      if (request !== id) return;
      groups = data;
      choose(groups.find(g => g.level === saved.level) || groups[0]);
    } catch { if (id === request) { toast("合集加载失败，请重试"); showToday(); } }
  }
  function updateCaption() {
    page.querySelector(".pn-current").textContent = video.title;
    const link = page.querySelector(".pn-source");
    link.href = "https://www.bilibili.com/video/" + video.bvid + "/";
  }
  function addRows(to) {
    const end = Math.min(to, group.episodes.length);
    for (; count < end; count++) {
      const v = group.episodes[count];
      const row = button([picture(v,160), h("span",{class:"pn-lesson-title"}, v.title),
        h("time",{},time(v.seconds))], () => selectVideo(v,row),
        {class:"pn-row", "aria-current":v === video ? "true" : null});
      list.append(row);
    }
    more.hidden = count >= group.episodes.length;
  }
  function choose(g) {
    leave();
    group = g;
    video = g.episodes.find(v => v.bvid === saved[g.level]) || g.episodes[0];
    remember();
    drills = h("section",{class:"pn-drills"});
    list = h("div",{class:"pn-list"});
    more = button("显示更多", () => addRows(count + 30), {class:"pn-more"});
    count = 0;
    page.replaceChildren(h("div",{class:"pn-today-bar"},h("h2",{},"视频合集"),button("‹ 返回今日",showToday)),
      h("nav",{class:"pn-levels","aria-label":"视频难度"},groups.map(t =>
        button(t.level,() => { if (t !== group) choose(t); },{"aria-pressed":String(t === group)}))),
      ...playerNodes(), drills, h("div",{class:"pn-directory"},
        h("h4",{},g.label),h("span",{},g.episodes.length + " 集")), list, more);
    poster();
    updateCaption();
    addRows(30);
    showPrepared(video);
  }
  function leave() {
    request++;
    stopDemo();
    clearTimeout(poll);
    if (stage?.querySelector("iframe")) poster();
  }
  new MutationObserver(() => { if (page.classList.contains("hidden")) leave(); })
    .observe(page,{attributes:true,attributeFilter:["class"]});
  window.addEventListener("pagehide", leave);
  async function load() {
    if (state.awake) sleepIris();
    stopPlayback();
    window.Listen?.pause();
    const id = ++request;
    page.textContent = "正在打开今日视频…";
    try {
      const data = await api(base + "/today");
      if (id !== request || page.classList.contains("hidden")) return;
      today = data;
      showToday();
    } catch {
      if (id === request) page.replaceChildren(button("课程加载失败，点此重试", load));
    }
  }
  PAGES.pronunciation = {title:"发音", load};
})();
