(() => {
  const base = "/api/pronunciation";
  const storageKey = "pronunciation.bigshot.first001.v1";
  const style = h("link", {rel:"stylesheet", href:base + "/reader.css?v=10"});
  document.head.append(style);
  const nav = h("button", {class:"nav-item", type:"button", "data-page":"pronunciation",
    onclick:() => showPage("pronunciation")});
  nav.innerHTML = '<svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/></svg><span class="nav-label">发音</span>';
  document.querySelector('.drawer-nav [data-page="materials"]').before(nav);
  const page = h("section", {id:"page-pronunciation", class:"page hidden"});
  document.querySelector("#page-grouped-review").before(page);
  let groups, group, video, stage, list, more, count, request = 0;
  let today, dailyLevel, audio, activeButton, drills, poll;
  const playerOrigin = "https://player.bilibili.com";
  const mobilePlayerOrigin = "https://www.bilibili.com";
  const mediaChannel = "saturn-pron-video-v1";
  let frame, frameOrigin, pauseReply, nextPause = 0;
  function position(bvid) {
    try { return Math.max(0, Number(localStorage.getItem(storageKey + "." + bvid)) || 0); }
    catch { return 0; }
  }
  function dropFrame() {
    frame?.remove();
    frame = null;
    frameOrigin = null;
    pauseReply?.finish(false);
  }
  function tell(type, id) {
    const target = frame?.contentWindow;
    if (!target) return;
    const message = {channel:mediaChannel, bvid:frame.dataset.bvid, type, id};
    if (frameOrigin) target.postMessage(message, frameOrigin);
    else target.postMessage(message, /Mobile/i.test(navigator.userAgent) ? mobilePlayerOrigin : playerOrigin);
  }
  window.addEventListener("message", e => {
    const m = e.data;
    if (!frame || e.source !== frame.contentWindow || ![playerOrigin,mobilePlayerOrigin].includes(e.origin) ||
        m?.channel !== mediaChannel || m.bvid !== frame.dataset.bvid) return;
    frameOrigin = e.origin;
    if (m.type === "ready") {
      if (pauseReply) tell("pause", pauseReply.id);
      return;
    }
    if (m.type === "play" || m.type === "playing") stopDemo();
    if (Number.isFinite(m.position) && m.duration > 0 && m.position <= m.duration && m.position >= 0) {
      try {
        const key = storageKey + "." + m.bvid;
        if (m.type === "ended") localStorage.removeItem(key);
        else if (m.position >= 1 || m.type === "seeked") localStorage.setItem(key, String(Math.floor(m.position)));
      } catch {}
    }
    if (m.type === "paused" && pauseReply && m.id === pauseReply.id) pauseReply.finish(true);
  });
  function pauseVideo() {
    if (!frame) return Promise.resolve(true);
    pauseReply?.finish(false);
    return new Promise(resolve => {
      const id = ++nextPause;
      const timer = setTimeout(() => pauseReply?.finish(false), 1600);
      pauseReply = {id, finish(ok) { clearTimeout(timer); pauseReply = null; resolve(ok); }};
      tell("pause", id);
    });
  }
  let inHub = false, moving = false;
  const levels = ["Easy", "Normal", "Hard"];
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
  function mountPlayer() {
    stopDemo();
    dropFrame();
    frame = h("iframe", {
      src:playerOrigin + "/player.html?bvid=" + video.bvid + "&p=1&poster=1&autoplay=0&danmaku=0&saturnPractice=1&t=" + position(video.bvid),
      "data-bvid":video.bvid, onload:() => tell("hello"),
      title:video.title, allow:"autoplay; fullscreen; picture-in-picture", allowfullscreen:""
    });
    stage.replaceChildren(frame);
  }
  function selectVideo(v, row) {
    video = v;
    remember();
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    row.setAttribute("aria-current","true");
    updateCaption();
    mountPlayer();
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
  function boardText(line) {
    if (!line.runs?.length) return h("span", {lang:"en"}, line.text);
    const label = h("span", {class:"pn-board-text", lang:"en"});
    for (const run of line.runs) {
      if (run.break) {
        label.append(document.createElement("br"));
        continue;
      }
      let part = document.createTextNode(run.text);
      for (const tag of [...(run.marks || [])].reverse()) {
        if (["small", "s", "u"].includes(tag)) part = h(tag, {}, part);
      }
      label.append(part);
    }
    return label;
  }
  function renderLines(lines, waiting = false, status) {
    drills.replaceChildren();
    if (!lines.length && !waiting && !["no_boards","needs_review"].includes(status)) return;
    drills.append(h("h4",{},"逐句跟读"));
    if (!lines.length) {
      drills.append(h("p",{class:"pn-notice"},status === "no_boards"
        ? "这集没有识别到原片讲解板书，可以直接看视频跟读。"
        : status === "needs_review" ? "跟读原句待核对，可以先跟着视频练习。" : "示范音频准备中，可以先看原片。"));
      return;
    }
    for (const [index, line] of lines.entries()) {
      const btn = button("▶", async () => {
        const wasPlaying = activeButton === btn;
        stopDemo();
        if (wasPlaying) return;
        const current = audio = new Audio(line.audio);
        activeButton = btn;
        btn.textContent = "■";
        btn.setAttribute("aria-pressed","true");
        current.onended = () => { if (audio === current) stopDemo(); };
        const fail = () => {
          if (audio !== current) return;
          stopDemo(); toast("示范音频加载失败，请重试");
        };
        current.onerror = fail;
        const paused = await pauseVideo();
        if (audio !== current) return;
        if (!paused && window.Capacitor?.isNativePlatform?.()) {
          stopDemo();
          toast("未连接视频控件，请在设置中检查更新后重试");
          return;
        }
        if (!paused) {
          const ok = await chooseDialog("请先暂停上方视频，再播放这句示范。", [
            {label:"取消",value:false},{label:"已暂停，播放示范",value:true}], {title:"逐句跟读"});
          if (audio !== current) return;
          if (!ok) { stopDemo(); return; }
        }
        current.play().catch(fail);
      }, {class:"pn-demo","aria-label":"播放示范 " + line.text,"aria-pressed":"false"});
      const row = h("div",{class:"pn-line", inert:"", "aria-hidden":"true"},boardText(line),btn);
      const label = "查看第 " + (index + 1) + " 句";
      const gate = button(h("span",{},label), async () => {
        if (gate.disabled) return;
        gate.disabled = true;
        const open = await chooseDialog("打开后会看到这句英文原文。", [
          {label:"先听视频",value:false},{label:"打开这句",value:true}],{title:label + "？"});
        gate.disabled = false;
        if (!gate.isConnected || page.classList.contains("hidden")) return;
        if (!open) { gate.focus({preventScroll:true}); return; }
        gate.remove();
        row.removeAttribute("inert");
        row.removeAttribute("aria-hidden");
        btn.focus({preventScroll:true});
      },{class:"pn-reveal"});
      drills.append(h("div",{class:"pn-shield"},row,gate));
    }
  }
  function playerNodes() {
    stage = h("div",{class:"pn-stage"});
    return [stage, h("div",{class:"pn-byline"}, h("span",{},"BigShot英语"),
      h("a",{class:"pn-source", target:"_blank", rel:"noopener noreferrer"}, "B 站原片 ↗")),
      h("h3",{class:"pn-current"})];
  }
  function levelSelector() {
    const labels = levels.map(level => h("span",{},level));
    const track = h("div",{class:"pn-scale","aria-hidden":"true"},labels);
    const slider = h("input",{type:"range",min:"0",max:"2",step:"1",
      value:levels.indexOf(dailyLevel),"aria-label":"视频难度"});
    function mark() {
      const index = Number(slider.value);
      slider.setAttribute("aria-valuetext",levels[index]);
      track.style.setProperty("--position",index);
      labels.forEach((label,i) => label.classList.toggle("selected",i === index));
    }
    mark();
    slider.oninput = mark;
    slider.onchange = () => {
      dailyLevel = levels[Number(slider.value)];
      saved.daily = {day:today.day, level:dailyLevel};
      try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch {}
      showToday();
      page.querySelector(".pn-selector input").focus({preventScroll:true});
    };
    return h("div",{class:"pn-selector"},track,slider);
  }
  function explain(event) {
    const trigger = event.currentTarget;
    const content = h("div",{},
      h("p",{},"先听原片，想核对哪句就打开哪句，再点 ▶ 听示范、跟读。"),
      h("p",{},"每天三个难度各选一集做跟读。左右滑动切档。"),
      h("p",{},"想自己选一集，点右上角的四格图标，三个难度的完整合集都在里面。"));
    chooseDialog(content,[{label:"知道了", value:true}],{title:"发音怎么练"}).then(() => trigger.focus());
  }
  function toolbar() {
    const icon = (name, path, click) => button(svgIcon(path),click,
      {class:"pn-icon","aria-label":name,title:name});
    return h("header",{class:"pn-controls"},
      h("time",{dateTime:today.day},today.day.slice(5).replace("-","/")),
      levelSelector(), h("div",{class:"pn-tools"},
        icon("Hub · 视频合集",'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',browse),
        icon("使用说明",'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.5"/>',explain)));
  }
  function showToday() {
    leave();
    video = today.levels[dailyLevel];
    drills = h("section",{class:"pn-drills"});
    page.replaceChildren(toolbar(), ...playerNodes(), drills);
    mountPlayer(); updateCaption();
    const lines = today.practice[dailyLevel];
    renderLines(lines, true, today.status?.[dailyLevel]);
    const id = request;
    if (!lines.length && !["no_boards","needs_review"].includes(today.status?.[dailyLevel])) {
      const refresh = async () => {
        try {
          const fresh = await api(base + "/today");
          if (request !== id) return;
          if (fresh.day !== today.day) { today = fresh; dailyLevel = today.level; showToday(); return; }
          today = fresh;
          if (today.practice[dailyLevel].length || ["no_boards","needs_review"].includes(today.status?.[dailyLevel])) {
            renderLines(today.practice[dailyLevel], false, today.status?.[dailyLevel]); return;
          }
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
      await changeView(true);
    } catch { if (id === request) { toast("合集加载失败，请重试"); showToday(); } }
  }
  async function changeView(toHub) {
    if (moving || inHub === toHub) return;
    moving = true;
    const dir = toHub ? 1 : -1;
    const id = request;
    try {
      // A back swipe already animates the outgoing page under the finger.
      if (!reduceMotion && !page.style.transform) {
        await page.animate([{transform:"none",opacity:1},
          {transform:"translateX(" + (-dir * 26) + "px)",opacity:0}],
          {duration:100,easing:"ease-in"}).finished;
      }
      if (id !== request || page.classList.contains("hidden")) return;
      inHub = toHub;
      if (toHub) choose(groups.find(g => g.level === dailyLevel) || groups[0]);
      else showToday();
      setTopbar();
      subSlide(page, dir);
      (toHub ? document.querySelector("#menu-btn") : page.querySelector(".pn-icon"))?.focus({preventScroll:true});
    } finally { moving = false; }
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
      const day = today.lesson_days?.[v.bvid];
      const detail = day ? h("time",{dateTime:day},day + " 上课") : h("span",{},time(v.seconds));
      const row = button([picture(v,160), h("span",{class:"pn-lesson-title"}, v.title), detail], () => selectVideo(v,row),
        {class:day ? "pn-row pn-taught" : "pn-row", "aria-current":v === video ? "true" : null});
      list.append(row);
    }
    more.hidden = count >= group.episodes.length;
  }
  function choose(g) {
    leave();
    const days = today.lesson_days || {};
    group = {...g, episodes: [...g.episodes].sort((a,b) => (days[b.bvid] || "").localeCompare(days[a.bvid] || ""))};
    video = group.episodes.find(v => v.bvid === saved[g.level]) || group.episodes[0];
    remember();
    list = h("div",{class:"pn-list"});
    more = button("显示更多", () => addRows(count + 30), {class:"pn-more"});
    count = 0;
    page.replaceChildren(h("nav",{class:"pn-levels","aria-label":"视频难度"},groups.map(t =>
        button(t.level,() => { if (t.level !== group.level) choose(t); },{"aria-pressed":String(t.level === group.level)}))),
      ...playerNodes(), h("div",{class:"pn-directory"},
        h("h4",{},g.label),h("span",{},g.episodes.length + " 集")), list, more);
    mountPlayer();
    updateCaption();
    addRows(30);
  }
  function leave() {
    request++;
    stopDemo();
    clearTimeout(poll);
    dropFrame();
  }
  new MutationObserver(() => { if (page.classList.contains("hidden")) leave(); })
    .observe(page,{attributes:true,attributeFilter:["class"]});
  window.addEventListener("pagehide", leave);
  async function load() {
    inHub = false;
    setTopbar();
    if (state.awake) sleepIris();
    stopPlayback();
    window.Listen?.pause();
    const id = ++request;
    page.textContent = "正在打开今日视频…";
    try {
      const data = await api(base + "/today");
      if (id !== request || page.classList.contains("hidden")) return;
      today = data;
      dailyLevel = saved.daily?.day === today.day && levels.includes(saved.daily.level) ? saved.daily.level : today.level;
      showToday();
    } catch {
      if (id === request) page.replaceChildren(button("课程加载失败，点此重试", load));
    }
  }
  PAGES.pronunciation = {title:"发音", load,
    subLevel:() => inHub ? {title:"发音 · 视频合集", back:() => changeView(false)} : null};
})();
