// 练这句：一句英文，听标准示范（Google Chirp 3 HD），看这句里该连读、弱读的地方，跟着读几遍。不打分。
// Practice.open({ text, audio })：audio 是 Iris 原声的地址；没有就由服务器合成示范。慢速是服务器按慢语速重新合成的。
(() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Saturn-Request": "1" }, body: JSON.stringify(body) })
    .then(async (r) => r.ok ? r.json() : Promise.reject(new Error((await r.json().catch(() => ({}))).detail || `出错了（${r.status}）`)));
  const SLOW = 0.75;
  const ICON = {
    play: '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.4-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z" fill="currentColor"/></svg>',
    pause: '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.2" fill="currentColor"/><rect x="13.5" y="5" width="4" height="14" rx="1.2" fill="currentColor"/></svg>',
  };
  function controls(label, phrase = false, group = "") {
    const name = esc(label);
    return `<div class="pr-controls" role="group" aria-label="${name}的播放速度">
      <button type="button" class="pr-listen" data-rate="1" aria-label="常速播放${name}">
        <span class="pr-symbol" aria-hidden="true">${ICON.play}</span>
        <span class="${phrase ? "fm-ph fm-" + esc(group) : ""}">${name}</span></button>
      <button type="button" class="pr-slow" data-rate="${SLOW}" aria-label="慢速播放${name}">0.75×</button>
    </div>`;
  }

  let ui = null; // 现在打开的面板

  function open({ text, audio = null }) {
    close();
    text = String(text || "").replace(/\s+/g, " ").trim();
    if (!text) return;
    const root = document.createElement("div");
    root.className = "pr-overlay";
    root.innerHTML = `
      <div class="pr-sheet" role="dialog" aria-modal="true" aria-label="练这句">
        <button type="button" class="pr-x" aria-label="关闭">×</button>
        <div class="pr-body">
          <p class="fm-sent">${esc(text)}</p>
          ${controls("整句")}
          <p class="pr-status" role="status"></p>
          <ul class="fm-places"></ul>
        </div>
      </div>`;
    document.body.append(root);
    const $ = (s) => root.querySelector(s);
    ui = { root, $, text, audio, urls: new Map(), active: null };
    root.addEventListener("click", onFlowClick);
    root.addEventListener("click", (e) => { if (e.target === root) close(); });
    $(".pr-x").onclick = close;
    document.addEventListener("keydown", onKey);
    loadFlow(ui);
  }

  function onKey(e) { if (e.key === "Escape") close(); }

  function close() {
    if (!ui) return;
    stop(ui);
    ui.root.remove();
    document.removeEventListener("keydown", onKey);
    ui = null;
  }

  // ---------- 读法标注：原句上用到技巧的地方画彩色下划线，下面逐条解释 ----------
  // 后端（flow_marks.py，纯代码）：每个词的字母分段 segs [{t, pid, group}]，词缝 joins [{pid, group, tight}]，
  // 每一处 places [{pid, group, text, note, say}]。group 决定颜色：link 连读、t（t/d 的变化）、y 合音、h h 脱落、red 口语缩读、weak 弱读
  function underline(pid, group, inner) {
    return pid ? `<span class="fm-ul fm-${group}" data-pid="${esc(pid)}">${inner}</span>` : inner;
  }
  async function loadFlow(u) {
    const r = await fetch("/api/practice/flow?text=" + encodeURIComponent(u.text)).then((x) => x.ok ? x.json() : null).catch(() => null);
    if (!r || ui !== u || !r.words?.length) return;
    // 原句照原样（标点也保留），只在用到技巧的字母下面画线；连着读的两个词，中间的空格也画上
    const source = u.text.replace(/’/g, "'");
    let html = "", pos = 0;
    r.words.forEach((w, i) => {
      const at = source.indexOf(w.text, pos);
      if (at < 0) return;
      const gap = u.text.slice(pos, at), j = r.joins[i - 1];
      html += j && j.tight && j.pid && /^\s+$/.test(gap) ? underline(j.pid, j.group, esc(gap)) : esc(gap);
      let offset = at;
      for (const g of w.segs) {
        const original = u.text.slice(offset, offset + g.t.length);
        html += underline(g.pid, g.group, esc(original));
        offset += g.t.length;
      }
      pos = at + w.text.length;
    });
    html += esc(u.text.slice(pos));
    u.$(".fm-sent").innerHTML = html;
    // 每一处：原文那几个词（点一下读给你听）＋一句说明
    u.$(".fm-places").innerHTML = (r.places || []).map((p) => `<li data-pid="${esc(p.pid)}" data-say="${esc(p.say || "")}">
        ${p.say ? controls(p.text, true, p.group) : `<span class="fm-ph fm-${esc(p.group)}">${esc(p.text)}</span>`}
        <span class="fm-note">${esc(p.note)}</span></li>`).join("")
      || `<li class="fm-none">这句没有明显的连读</li>`;
  }

  function onFlowClick(e) {
    const u = ui;
    if (!u) return;
    const button = e.target.closest("button[data-rate]");
    if (button) {
      const row = button.closest("li[data-say]");
      return play(u, button, row ? row.dataset.say : u.text, row ? null : u.audio);
    }
    const mark = e.target.closest(".fm-sent [data-pid]");
    if (!mark) return;
    const li = u.root.querySelector(`.fm-places li[data-pid="${CSS.escape(mark.dataset.pid)}"]`);
    if (!li) return;
    li.scrollIntoView({ block: "nearest", behavior: "smooth" });
    li.classList.remove("fm-flash"); void li.offsetWidth; li.classList.add("fm-flash");
  }
  function stop(u) {
    const active = u.active;
    if (!active) return;
    u.active = null;
    if (active.player) {
      active.player.onended = active.player.onerror = active.player.onpause = null;
      active.player.pause();
    }
    active.button.removeAttribute("data-state");
    active.button.setAttribute("aria-label", active.label);
    const symbol = active.button.querySelector(".pr-symbol");
    if (symbol) symbol.innerHTML = ICON.play;
  }

  async function play(u, button, text, original) {
    const same = u.active?.button === button;
    stop(u);
    if (same) return;
    u.$(".pr-status").textContent = "";
    const rate = Number(button.dataset.rate);
    const active = { button, label: button.getAttribute("aria-label"), player: null };
    u.active = active;
    button.dataset.state = "loading";
    button.setAttribute("aria-label", "取消" + active.label);
    try {
      let item = { url: original, speed: rate };
      if (!original) {
        const key = JSON.stringify([text, rate]);
        if (!u.urls.has(key)) {
          const request = post("/api/practice/tts", { text, rate }).then((r) => {
            if (!r.audio_url) throw new Error("暂时没有音频，请再点一次");
            return { url: r.audio_url, speed: r.rate_applied ? 1 : rate };
          }).catch((err) => { u.urls.delete(key); throw err; });
          u.urls.set(key, request);
        }
        item = await u.urls.get(key);
      }
      if (u.active !== active) return;
      const player = active.player = new Audio(item.url);
      player.playbackRate = item.speed;
      player.onended = player.onpause = () => { if (u.active === active) stop(u); };
      player.onerror = () => {
        if (u.active !== active) return;
        u.urls.delete(JSON.stringify([text, rate]));
        stop(u);
        u.$(".pr-status").textContent = "音频播放失败，点一下重试";
      };
      await player.play();
      if (u.active !== active) return;
      button.dataset.state = "playing";
      button.setAttribute("aria-label", "停止" + active.label);
      const symbol = button.querySelector(".pr-symbol");
      if (symbol) symbol.innerHTML = ICON.pause;
    } catch (err) {
      if (u.active !== active) return;
      stop(u);
      u.$(".pr-status").textContent = err.message || "播放失败，请再点一次";
    }
  }

  // ---------- 一条消息里练哪句 ----------
  const CJK = /[㐀-鿿]/;
  // Iris 的回复：只取英文句子；整段都是英文时用她的原声做示范
  function fromReply(text, audio) {
    const plain = String(text || "").trim();
    if (!plain || !/[A-Za-z]/.test(plain)) return null;
    if (!CJK.test(plain)) return { text: plain, audio };
    const en = plain.split(/(?<=[.!?。！？])\s*|\n+/).map((s) => s.trim()).filter((s) => s && !CJK.test(s) && /[A-Za-z]{2}/.test(s));
    return en.length ? { text: en.join(" "), audio: null } : null;
  }
  // 你说的话：用改好的完整英文；旧消息没有的话，把改动套到原句上
  function fromUser(line) {
    const en = line.querySelector(".practice-en")?.dataset.en;
    if (en) return { text: en, audio: null };
    const parts = [];
    const walk = (n) => {
      for (const c of n.childNodes) {
        if (c.nodeType === 3) parts.push(c.textContent);
        else if (c.classList?.contains("fix-style")) parts.push(c.querySelector(".fix-note")?.textContent.replace(/^\s*→\s*/, "") || "");
        else if (c.classList?.contains("fix")) parts.push([...c.childNodes].filter((x) => x.nodeName !== "DEL").map((x) => x.textContent).join(""));
        else if (!["IMG", "BUTTON", "AUDIO"].includes(c.nodeName) && !c.classList?.contains("thumbs") && !c.classList?.contains("user-en")) walk(c);
      }
    };
    walk(line.querySelector(".user-text") || line);
    const text = parts.join("").replace(/\s+/g, " ").trim();
    return text && !CJK.test(text) && /[A-Za-z]{2}/.test(text) ? { text, audio: null } : null;
  }

  window.Practice = { open, close, fromReply, fromUser };
})();
