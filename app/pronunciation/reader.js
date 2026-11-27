(() => {
  const base = "/api/pronunciation";
  const storageKey = "pronunciation.bigshot.first001.v1";
  const style = h("link", {rel:"stylesheet", href:base + "/reader.css?v=blur5r"});
  document.head.append(style);
  const nav = h("button", {class:"nav-item", type:"button", "data-page":"pronunciation",
    onclick:() => showPage("pronunciation")});
  nav.innerHTML = '<svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4"/></svg><span class="nav-label">发音</span>';
  document.querySelector('.drawer-nav [data-page="materials"]').before(nav);
  const page = h("section", {id:"page-pronunciation", class:"page hidden"});
  document.querySelector("#page-grouped-review").before(page);
  let groups, group, video, stage, list, more, count, request = 0;
  let today, loadedDay, audio, replayButton, drills, poll;
  const gapKey = storageKey + ".loopGapTenths";
  const maxGapTenths = 30;
  let looping = false, gapTenths = 1, loopButton, lastClip, replayTimer, endedAt, playbackId = 0;
  try {
    const stored = Number(localStorage.getItem(gapKey));
    if (Number.isInteger(stored) && stored >= 1 && stored <= maxGapTenths) gapTenths = stored;
  } catch {}
  const holdMs = 820;
  const revealKey = storageKey + ".revealed";
  const revealVersion = 6;
  let revealedLesson, openedLines = new Set(), pendingGate, gateTimer;
  // 揭开：按住时每个词按自己的时差从模糊变清晰；没按够就松手，同一段动画从当前位置原样倒放回模糊；再按住从当前位置接着往清晰走
  function sweep(shield, forward) {
    if (reduceMotion) return;
    let anims = shield.pnAnims;
    if (!anims) {
      if (!forward) return;
      anims = shield.pnAnims = [...shield.querySelectorAll(".pn-ink")].map(el => {
        const css = getComputedStyle(el);
        return el.animate([{filter:"blur(5px)",opacity:.56},{filter:"none",opacity:1}],
          {duration:parseFloat(css.getPropertyValue("--pn-focus-time")) || 400,
           delay:parseFloat(css.getPropertyValue("--pn-delay")) || 0,
           easing:"cubic-bezier(.35,0,.25,1)", fill:"both"});
      });
    } else {
      // 只在换方向时倒转；已经朝这个方向走（或走完）的不要再 play()，播完的动画 play() 会从头重放，揭开时闪一下
      for (const a of anims) if ((a.playbackRate > 0) !== forward) a.reverse();
    }
    // 倒放到头（完全模糊）或正放到头（揭开后）都把动画收掉，交回样式表
    Promise.all(anims.map(a => a.finished)).then(() => {
      if (shield.pnAnims !== anims || (anims[0].playbackRate > 0) !== forward) return;
      if (forward && !shield.classList.contains("pn-revealed")) return;
      anims.forEach(a => a.cancel());
      shield.pnAnims = null;
    }, () => {});
  }
  function elapsed(shield) {
    const a = shield.pnAnims?.[0];
    return a ? Math.max(0, Number(a.currentTime) || 0) : 0;
  }
  function loadReveals() {
    const id = today.day + "/" + today.video.bvid;
    if (id === revealedLesson) return;
    revealedLesson = id;
    openedLines = new Set();
    try {
      const record = JSON.parse(localStorage.getItem(revealKey));
      if (record?.version === revealVersion && record.id === id && Array.isArray(record.lines)) openedLines = new Set(record.lines);
    } catch {}
  }
  function disarmGate(rewind = true) {
    clearTimeout(gateTimer);
    const shield = pendingGate?.parentElement;
    shield?.classList.remove("pn-holding");
    if (shield && rewind) sweep(shield, false);
    pendingGate = null;
  }
  document.addEventListener("pointerdown", e => {
    if (pendingGate && (!e.isPrimary || !pendingGate.contains(e.target))) disarmGate();
  }, true);
  window.addEventListener("scroll", () => { if (pendingGate) disarmGate(); }, {capture:true, passive:true});
  window.addEventListener("blur", disarmGate);
  document.addEventListener("visibilitychange", () => { if (document.hidden) disarmGate(); });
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
    if (m.type === "play" || m.type === "playing") stopLoop();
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
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(storageKey)) || {}; } catch {}
  const button = (label, click, attrs = {}) => h("button", {type:"button", onclick:click, ...attrs}, label);
  const time = seconds => Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2,"0");
  function picture(v, width) {
    const img = h("img", {alt:"", loading:"lazy", referrerpolicy:"no-referrer"});
    if (v.cover) {
      const url = new URL(v.cover, "https://www.bilibili.com");
      url.protocol = "https:";
      const thumb = new URL(url);
      thumb.pathname += "@" + width + "w.webp";
      img.addEventListener("error", () => { img.src = url.href; }, {once:true});
      img.src = thumb.href;
    }
    return img;
  }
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
    playbackId++;
    clearTimeout(replayTimer);
    endedAt = null;
    if (audio) {
      audio.onended = audio.onerror = null;
      audio.pause();
      audio = null;
    }
  }
  function updateLoopButton() {
    if (!loopButton) return;
    loopButton.setAttribute("aria-pressed", String(looping));
    const seconds = (gapTenths / 10).toFixed(1);
    loopButton.setAttribute("aria-label", "循环跟读，间隔 " + seconds + " 秒");
    loopButton.querySelector("span").textContent = seconds + "s";
  }
  function stopLoop() {
    looping = false;
    stopDemo();
    updateLoopButton();
  }
  function scheduleRepeat() {
    clearTimeout(replayTimer);
    if (!looping || !audio || endedAt == null) return;
    const id = playbackId;
    replayTimer = setTimeout(() => {
      if (id !== playbackId || !looping) return;
      endedAt = null;
      audio.currentTime = 0;
      audio.play().catch(() => { if (id === playbackId) stopLoop(); });
    }, Math.max(0, gapTenths * 100 - (performance.now() - endedAt)));
  }
  function repeatControl() {
    let press, slid = false;
    const arrows = svgIcon('<path d="M3.5 11V9a4 4 0 0 1 4-4H19m-3-3 3 3-3 3M20.5 13v2a4 4 0 0 1-4 4H5m3 3-3-3 3-3"/>');
    const el = loopButton = button([arrows,h("span",{})], () => {
      if (slid) return;
      if (looping) { stopLoop(); return; }
      looping = true;
      updateLoopButton();
      if (!audio && lastClip) lastClip.start();
    }, {class:"pn-repeat"});
    function setGap(value) {
      const next = Math.max(1,Math.min(maxGapTenths,value));
      if (next === gapTenths) return;
      gapTenths = next;
      try { localStorage.setItem(gapKey,String(next)); } catch {}
      updateLoopButton();
      haptic("tick");
      scheduleRepeat();
    }
    el.onpointerdown = e => {
      if (!e.isPrimary || e.button !== 0) return;
      slid = false;
      press = {id:e.pointerId, y:e.clientY, gap:gapTenths};
      el.classList.add("pn-adjusting");
      el.setPointerCapture(e.pointerId);
    };
    el.onpointermove = e => {
      if (press?.id !== e.pointerId) return;
      const dy = press.y - e.clientY;
      if (Math.abs(dy) >= 10) slid = true;
      if (slid) setGap(press.gap + Math.round(dy/8));
    };
    el.onlostpointercapture = el.onpointerup = () => { press = null; el.classList.remove("pn-adjusting"); };
    el.onpointercancel = () => { el.onpointerup(); slid = true; };
    el.onkeydown = e => {
      slid = false;
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
      e.preventDefault();
      setGap(gapTenths + (e.key === "ArrowUp" ? 1 : -1));
    };
    updateLoopButton();
    return el;
  }
  function wordText(line, playRange) {
    const label = h("span", {class:"pn-board-text pn-selectable", lang:"en"});
    const runs = line.runs?.length ? line.runs : [{text:line.text}];
    const source = runs.map(run => run.break ? " " : run.text).join("");
    const words = Array.from(source.matchAll(/[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)*/g));
    // Follow written word order across both authored and wrapped lines.
    const sweepMs = Math.min(660, Math.max(0, words.length - 1) * 110);
    label.style.setProperty("--pn-focus-time", (holdMs + 140 - sweepMs) + "ms");
    function ink(i, attrs = {}, part = null) {
      const span = h("span", {class:"pn-ink", ...attrs}, part);
      const pos = Math.max(0, i) / Math.max(1, words.length - 1);
      span.style.setProperty("--pn-delay", Math.round(pos * sweepMs) + "ms");
      return span;
    }
    const nodes = words.map((word, i) => ink(i, {"data-word":String(i)}));
    let offset = 0, idx = 0;
    for (const run of runs) {
      if (run.break) {
        // 板书上的换行不照搬：手机屏幕会自己折行，照搬会留下只有一个词的行
        label.append(" ");
        offset++;
        continue;
      }
      const limit = offset + run.text.length;
      while (offset < limit) {
        while (idx < words.length && offset >= words[idx].index + words[idx][0].length) idx++;
        const word = words[idx];
        const inside = word && offset >= word.index;
        const end = Math.min(limit, word ? word.index + (inside ? word[0].length : 0) : limit);
        let part = document.createTextNode(source.slice(offset, end));
        for (const tag of [...(run.marks || [])].reverse()) {
          if (["small","u","s"].includes(tag)) part = h(tag, {}, part);
        }
        if (inside) {
          if (!nodes[idx].parentNode) label.append(nodes[idx]);
          nodes[idx].append(part);
        } else label.append(source.slice(offset,end).trim() ? ink(idx-1,{},part) : part);
        offset = end;
      }
    }
    function highlight(first,last, className = "pn-selected") {
      nodes.forEach((node,i) => node.classList.toggle(className, i >= first && i <= last));
    }
    let drag = null, timer;
    function hit(x,y) {
      const node = document.elementFromPoint(x,y)?.closest("[data-word]");
      return node && label.contains(node) ? Number(node.dataset.word) : null;
    }
    // 拖选时：手指在哪一行就选这一行离手指最近的词；拖过行尾 = 这一行最后一个词，行间空白算最近的一行
    function nearest(x,y) {
      let best = null;
      nodes.forEach((node,i) => {
        for (const r of node.getClientRects()) {
          const dy = y < r.top ? r.top - y : y > r.bottom ? y - r.bottom : 0;
          const dx = x < r.left ? r.left - x : x > r.right ? x - r.right : 0;
          const score = dy * 1000 + dx;
          if (!best || score < best.score) best = {score, i};
        }
      });
      return best ? best.i : null;
    }
    function end(commit) {
      clearTimeout(timer);
      const gesture = drag;
      drag = null;
      if (!gesture) return;
      if (gesture.selecting) highlight(-1,-1,"pn-drag-word");
      if (commit) playRange(Math.min(gesture.first,gesture.last),Math.max(gesture.first,gesture.last));
    }
    function begin(x,y,mouse) {
      end(false);
      const i = hit(x,y);
      if (i === null || !line.word_count) return;
      drag = {x,y,first:i,last:i,selecting:mouse,lastTick:0,mouse};
      if (!mouse) timer = setTimeout(() => {
        if (!drag || !label.isConnected || page.classList.contains("hidden")) return;
        drag.selecting = true;
        highlight(i,i,"pn-drag-word");
      }, 200);
    }
    function move(x,y) {
      if (!drag) return;
      if (!drag.selecting) {
        if (Math.hypot(x-drag.x,y-drag.y) > 8) end(false);
        return;
      }
      const i = nearest(x,y);
      if (i === null || i === drag.last) return;
      const expanding = Math.abs(i-drag.first) > Math.abs(drag.last-drag.first);
      const now = performance.now();
      if (expanding && !drag.mouse && now-drag.lastTick >= 85) {
        haptic("tick");
        drag.lastTick = now;
      }
      drag.last = i;
      highlight(Math.min(drag.first,drag.last),Math.max(drag.first,drag.last),"pn-drag-word");
    }
    // Allow a normal swipe to scroll. Only a deliberate hold claims touch movement.
    label.addEventListener("touchstart", e => {
      if (e.touches.length !== 1) { end(false); return; }
      begin(e.touches[0].clientX,e.touches[0].clientY,false);
    }, {passive:true});
    label.addEventListener("touchmove", e => {
      if (e.touches.length !== 1 || !e.cancelable) { end(false); return; }
      if (drag?.selecting) e.preventDefault();
      move(e.touches[0].clientX,e.touches[0].clientY);
    }, {passive:false});
    label.addEventListener("touchend", e => {
      if (!drag) return;
      if (e.cancelable) e.preventDefault();
      end(e.touches.length === 0);
    }, {passive:false});
    label.addEventListener("touchcancel", () => end(false));
    label.onpointerdown = e => {
      // The drawer starts its drag on a bubbling pointerdown near the left edge.
      // Keep this gesture here, while allowing ordinary vertical scrolling.
      e.stopPropagation();
      if (e.pointerType === "touch" || e.button !== 0) return;
      begin(e.clientX,e.clientY,true);
      if (drag) label.setPointerCapture(e.pointerId);
    };
    label.onpointermove = e => { if (e.pointerType !== "touch") move(e.clientX,e.clientY); };
    label.onpointerup = e => { if (e.pointerType !== "touch") end(true); };
    label.onpointercancel = e => { if (e.pointerType !== "touch") end(false); };
    label.oncontextmenu = label.onselectstart = e => e.preventDefault();
    return {label, highlight};
  }

  function renderLines(lines, waiting = false, status) {
    disarmGate();
    loadReveals();
    drills.replaceChildren();
    if (!lines.length && !waiting && !["no_boards","needs_review"].includes(status)) return;
    const header = h("header",{class:"pn-drill-head"},h("h4",{},"逐句跟读"));
    if (lines.some(line => line.word_count > 0)) {
      replayButton = button(svgIcon('<path d="M7 4.8a1 1 0 0 1 1.5-.86l11.3 7.2a1 1 0 0 1 0 1.72l-11.3 7.2A1 1 0 0 1 7 19.2Z"/>'), () => {
        stopLoop();
        lastClip?.start();
      }, {class:"pn-replay","aria-label":"播放选中片段一次",disabled:""});
      header.append(h("div",{class:"pn-transport"},replayButton,repeatControl()));
    }
    drills.append(header);
    if (!lines.length) {
      drills.append(h("p",{class:"pn-notice"},status === "no_boards"
        ? "这集没有识别到原片讲解板书，可以直接看视频跟读。"
        : status === "needs_review" ? "跟读原句待核对，可以先跟着视频练习。" : "原声音频准备中，可以先看原片。"));
      return;
    }
    for (const [index, line] of lines.entries()) {
      const words = wordText(line, play);
      function play(first,last) {
        if (!line.word_count) return;
        const url = line.original + "/" + first + "/" + last;
        if (lastClip?.url !== url || lastClip.words !== words) {
          lastClip?.words.highlight(-1,-1);
          const player = new Audio(url);
          lastClip = {url, words, start:() => startPlayback(player)};
          words.highlight(first,last);
          replayButton.disabled = false;
        }
        lastClip.start();
      }
      async function startPlayback(current) {
        stopDemo();
        const id = playbackId;
        audio = current;
        current.currentTime = 0;
        current.onended = () => {
          if (id !== playbackId) return;
          if (!looping) { stopDemo(); return; }
          endedAt = performance.now();
          scheduleRepeat();
        };
        current.onerror = () => {
          if (id === playbackId) { stopLoop(); toast("原声加载失败，请重试"); }
        };
        const paused = await pauseVideo();
        if (id !== playbackId) return;
        if (!paused && window.Capacitor?.isNativePlatform?.()) {
          stopLoop(); toast("请先暂停上方视频，再播放原声"); return;
        }
        if (!paused) {
          const ok = await chooseDialog("请先暂停上方视频，再播放原声。", [
            {label:"取消",value:false},{label:"已暂停，播放原声",value:true}],{title:"原声跟读"});
          if (id !== playbackId) return;
          if (!ok) { stopLoop(); return; }
        }
        if (current.error) current.load();
        current.play().catch(() => { if (id === playbackId) {stopLoop(); toast("原声播放失败，请重试");} });
      }
      const key = index + "/" + line.text;
      const open = openedLines.has(key);
      const row = h("div",{class:"pn-line", inert:open ? null : "", "aria-hidden":open ? null : "true", tabindex:"-1"},words.label);
      const shield = h("div",{class:"pn-shield"},row);
      drills.append(shield);
      if (open) continue;
      const gate = h("button",{type:"button",class:"pn-reveal","aria-label":"长按揭开第 "+(index+1)+" 句"});
      let origin;
      function cancel() {
        if (pendingGate === gate) disarmGate();
        origin = null;
      }
      function start() {
        disarmGate();
        pendingGate = gate;
        shield.classList.add("pn-holding");
        sweep(shield, true);
        gateTimer = setTimeout(() => {
          const keyboard = !origin;
          disarmGate(false);
          if (!gate.isConnected || page.classList.contains("hidden") || document.hidden) return;
          openedLines.add(key);
          shield.classList.add("pn-revealed");
          sweep(shield, true);  // 让剩下的词放完，结束后把动画交回样式表
          try { localStorage.setItem(revealKey, JSON.stringify({version:revealVersion,id:revealedLesson,lines:[...openedLines]})); } catch {}
          gate.remove();
          row.removeAttribute("inert");
          row.removeAttribute("aria-hidden");
          if (keyboard) row.focus({preventScroll:true});
        }, Math.max(0, holdMs - elapsed(shield)));
      }
      gate.onpointerdown = e => {
        if (!e.isPrimary || e.button !== 0) return;
        e.stopPropagation();
        origin = {x:e.clientX,y:e.clientY};
        gate.setPointerCapture(e.pointerId);
        start();
      };
      gate.onpointermove = e => {
        if (origin && Math.hypot(e.clientX-origin.x,e.clientY-origin.y)>10) cancel();
      };
      gate.onpointerup = gate.onpointercancel = gate.onlostpointercapture = gate.onblur = cancel;
      gate.oncontextmenu = e => e.preventDefault();
      gate.onkeydown = e => {
        if (e.key === "Escape") cancel();
        if (e.key !== " " && e.key !== "Enter") return;
        e.preventDefault();
        if (!e.repeat) { origin = null; start(); }
      };
      gate.onkeyup = cancel;
      shield.append(gate);
    }
  }
  function playerNodes() {
    stage = h("div",{class:"pn-stage"});
    return [stage, h("div",{class:"pn-byline"},"英语老师Lee"),
      h("h3",{class:"pn-current"})];
  }
  function explain(event) {
    const trigger = event.currentTarget;
    const step = (label, text) => h("p",{class:"pn-guide-step"},h("strong",{},label),text);
    const content = h("div",{class:"pn-guide"},
      h("p",{},"这是一个独立的板块，用于纠正你的英文发音。"),
      h("p",{},"跟着视频里的老师学发音，开口读、跟着练就行。这里的练习不计入 GAP，你也不用做笔记。"),
      h("h3",{},"功能讲解"),
      step("先听原片","点视频播放，先听一遍，再看老师逐句讲解。"),
      step("揭开一句","按住下方模糊的句子，直到它变清晰。每次只揭开这一句。"),
      step("挑一段跟读","轻点一个词，或长按后拖过几个连续的词。松手听原声，再模仿它的轻重和节奏。"),
      step("重听或循环","选中的词会保持高亮。点 ▶ 重听一遍。点双箭头循环，再点停止。按住双箭头可看间隔，上滑延长、下滑缩短，范围是 0.1 到 3 秒。"),
      step("回看往期","点右上角四格图标进入合集。上过的课标有日期，返回今日视频后，已经揭开的句子仍然可见。"),
      h("p",{class:"pn-guide-closing"},"每天只看一个视频，十分钟左右。",h("br"),"坚持三个月，会有神奇的事情发生。"));
    chooseDialog(content,[{label:"知道了", value:true}],{title:"发音专题训练"}).then(() => trigger.focus());
  }
  function toolbar() {
    const icon = (name, path, click) => button(svgIcon(path),click,
      {class:"pn-icon","aria-label":name,title:name});
    return h("header",{class:"pn-controls"},
      h("time",{dateTime:today.day},today.day.slice(5).replace("-","/")),
      h("div",{class:"pn-tools"},
        icon("Hub · 视频合集",'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',browse),
        icon("使用说明",'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.5"/>',explain)));
  }
  function showToday(refreshNow = false) {
    leave();
    video = today.video;
    if (!video) {
      page.replaceChildren(h("p", {class:"pn-notice"}, "今日视频准备中…"));
      poll = setTimeout(load, 15000);
      return;
    }
    drills = h("section",{class:"pn-drills"});
    page.replaceChildren(toolbar(), ...playerNodes(), drills);
    mountPlayer(); updateCaption();
    const lines = today.lines;
    renderLines(lines, true, today.status);
    const id = request;
    function delay() {
      const pending = !today.lines.length && !["no_boards","needs_review"].includes(today.status);
      return 1000 * Math.min(today.refresh_after || 120, pending ? 60 : Infinity);
    }
    async function refresh() {
      try {
        const fresh = await api(base + "/feed/today");
        if (request !== id) return;
        loadedDay = shanghaiStudyDay();
        if (fresh.day !== today.day || fresh.video?.bvid !== today.video?.bvid) {
          today = fresh; showToday(); return;
        }
        const changed = fresh.status !== today.status || JSON.stringify(fresh.lines) !== JSON.stringify(today.lines);
        today = fresh;
        if (changed) renderLines(today.lines, false, today.status);
        poll = setTimeout(refresh, delay());
      } catch { if (request === id) poll = setTimeout(refresh, 60000); }
    }
    if (refreshNow) refresh();
    else poll = setTimeout(refresh, delay());
  }
  async function browse() {
    stopLoop();
    const id = ++request;
    try {
      const data = groups || await api(base + "/feed/videos");
      if (request !== id) return;
      if (!data[0]?.episodes?.length) { toast("还没有可浏览的视频"); return; }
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
      if (toHub) choose(groups[0]);
      else showToday();
      setTopbar();
      subSlide(page, dir);
      (toHub ? document.querySelector("#menu-btn") : page.querySelector(".pn-icon"))?.focus({preventScroll:true});
    } finally { moving = false; }
  }
  function updateCaption() {
    page.querySelector(".pn-current").textContent = video.title;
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
    page.replaceChildren(...playerNodes(), h("div",{class:"pn-directory"},
        h("h4",{},g.label),h("span",{},g.episodes.length + " 集")), list, more);
    mountPlayer();
    updateCaption();
    addRows(30);
  }
  function leave() {
    disarmGate();
    request++;
    stopLoop();
    lastClip = null;
    replayButton = null;
    loopButton = null;
    clearTimeout(poll);
    dropFrame();
  }
  new MutationObserver(() => { if (page.classList.contains("hidden")) leave(); })
    .observe(page,{attributes:true,attributeFilter:["class"]});
  window.addEventListener("pagehide", leave);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stopLoop(); });
  async function load() {
    inHub = false;
    setTopbar();
    if (state.awake) sleepIris();
    stopPlayback();
    window.Listen?.pause();
    groups = null;
    if (today?.video && loadedDay === shanghaiStudyDay()) {
      showToday(true);
      return;
    }
    const id = ++request;
    page.textContent = "正在打开今日视频…";
    try {
      const data = await api(base + "/feed/today");
      if (id !== request || page.classList.contains("hidden")) return;
      today = data;
      loadedDay = shanghaiStudyDay();
      showToday();
    } catch {
      if (id === request) page.replaceChildren(button("课程加载失败，点此重试", load));
    }
  }
  PAGES.pronunciation = {title:"发音", load,
    subLevel:() => inHub ? {title:"发音 · 视频合集", back:() => changeView(false)} : null};
})();
