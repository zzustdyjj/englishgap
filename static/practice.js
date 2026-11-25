// 练这句：一句英文，听标准示范（Google Chirp 3 HD），看这句里该连读、弱读的地方，跟着读几遍。不打分。
// Practice.open({ text, audio })：audio 是 Iris 原声的地址；没有就由服务器合成示范。慢速是服务器按慢语速重新合成的。
(() => {
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Saturn-Request": "1" }, body: JSON.stringify(body) })
    .then(async (r) => r.ok ? r.json() : Promise.reject(new Error((await r.json().catch(() => ({}))).detail || `出错了（${r.status}）`)));
  const SLOW = 0.75;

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
          <div class="pr-row">
            <button type="button" class="pr-demo">▶ 听示范</button>
            <button type="button" class="pr-slow">慢一点</button>
          </div>
          <p class="pr-status" role="status"></p>
          <ul class="fm-places"></ul>
        </div>
      </div>`;
    document.body.append(root);
    const $ = (s) => root.querySelector(s);
    ui = { root, $, text, audio, demo: {}, player: new Audio(), flow: null };
    root.addEventListener("click", (e) => { if (e.target === root) close(); });
    $(".pr-x").onclick = close;
    $(".pr-demo").onclick = () => demo(1);
    $(".pr-slow").onclick = () => demo(SLOW);
    document.addEventListener("keydown", onKey);
    loadFlow(ui);
  }

  function onKey(e) { if (e.key === "Escape") close(); }

  function close() {
    if (!ui) return;
    ui.player.pause();
    ui.root.remove();
    document.removeEventListener("keydown", onKey);
    ui = null;
  }

  const status = (t) => { if (ui) ui.$(".pr-status").textContent = t || ""; };

  // ---------- 读法标注：直接画在句子上 ----------
  // 后端（flow_marks.py，纯代码）给每个词分好段：segs [{t, cls, ruby, rid}]；词缝 joins [{tight, glide}]
  function word(w) {
    const parts = [];
    let k = 0;
    while (k < w.segs.length) {
      const s = w.segs[k];
      const span = (g) => `<span class="${g.cls.map((c) => "fm-" + c).join(" ")}">${esc(g.t)}</span>`;
      if (s.rid == null) { parts.push(span(s)); k++; continue; }
      let inner = "";
      while (k < w.segs.length && w.segs[k].rid === s.rid) inner += span(w.segs[k++]);
      parts.push(`<ruby>${inner}<rt>${esc(s.ruby)}</rt></ruby>`);
    }
    return `<span class="fm-w${w.weak ? " fm-weak" : ""}" title="${esc(w.ipa ? "/" + w.ipa + "/" : "")}">${parts.join("")}</span>`;
  }
  async function loadFlow(u) {
    const r = await fetch("/api/practice/flow?text=" + encodeURIComponent(u.text)).then((x) => x.ok ? x.json() : null).catch(() => null);
    if (!r || ui !== u || !r.words.length) return;
    u.flow = r;
    let html = "";
    r.words.forEach((w, i) => {
      html += word(w);
      const j = r.joins[i];
      if (!j) return;
      html += j.tight ? (j.glide ? `<span class="fm-g">${j.glide}</span>` : "") : " ";
    });
    u.$(".fm-sent").innerHTML = html;
    // 每一处：上面是原文那几个词，下面一行小字说重点
    u.$(".fm-places").innerHTML = (r.places || []).map((p) =>
      `<li><span class="fm-ph">${esc(p.text)}</span><span class="fm-note">${esc(p.note)}</span></li>`).join("")
      || `<li class="fm-none">这句没有明显的连读</li>`;
  }

  // ---------- 示范：正常和慢速各合成一次，之后直接放 ----------
  async function demo(rate) {
    const u = ui;
    if (!u) return;
    let item = u.demo[rate];
    if (!item) {
      if (u.audio) item = { url: u.audio, playRate: rate }; // Iris 自己的原声：慢速只能放慢播放
      else {
        status(rate === 1 ? "生成示范…" : "生成慢速示范…");
        try {
          const r = await post("/api/practice/tts", { text: u.text, rate });
          item = { url: r.audio_url, playRate: r.rate_applied ? 1 : rate };
        } catch (e) { return ui === u && status(e.message); }
        if (ui !== u) return;
        status("");
      }
      if (!item.url) return status("没生成出声音");
      u.demo[rate] = item;
    }
    u.player.pause();
    u.player.src = item.url;
    u.player.playbackRate = item.playRate;
    u.player.play().catch(() => status("播放不了，请再点一次"));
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
