// 练这句：一句英文，先听示范，再跟读，腾讯口语评测按音素打分，并标出这句里该连读、弱读的地方。
// Practice.open({ text, audio })：audio 是 Iris 原声的地址；没有就用 TTS（Cherry）合成示范。
(() => {
  const ARPA = { aa: "ɑ", ae: "æ", ah: "ʌ", ao: "ɔ", aw: "aʊ", ay: "aɪ", b: "b", ch: "tʃ", d: "d", dh: "ð", eh: "ɛ", er: "ɝ", ey: "eɪ", f: "f", g: "ɡ", hh: "h",
    ih: "ɪ", iy: "i", jh: "dʒ", k: "k", l: "l", m: "m", n: "n", ng: "ŋ", ow: "oʊ", oy: "ɔɪ", p: "p", r: "r", s: "s", sh: "ʃ", t: "t", th: "θ", uh: "ʊ", uw: "u", v: "v", w: "w", y: "j", z: "z", zh: "ʒ" };
  const TAG = { 1: "多读", 2: "漏读", 3: "读错", 4: "词典里没有" };
  const WORKLET = `class Cap extends AudioWorkletProcessor{process(i){const c=i[0]&&i[0][0];if(c)this.port.postMessage(c.slice(0));return true}}registerProcessor('cap',Cap)`;
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const ipa = (p, stressed) => p ? (p === "ah" && !stressed ? "ə" : p === "er" && !stressed ? "ɚ" : ARPA[p] || p) : "–";
  const pct = (v, k) => v == null || v < 0 ? null : v * k;
  const tone = (s) => s == null ? "none" : s >= 80 ? "good" : s >= 60 ? "ok" : "bad";
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Saturn-Request": "1" }, body: JSON.stringify(body) })
    .then(async (r) => r.ok ? r.json() : Promise.reject(new Error((await r.json().catch(() => ({}))).detail || `出错了（${r.status}）`)));

  let ui = null; // 现在打开的面板

  function open({ text, audio = null }) {
    close();
    text = String(text || "").replace(/\s+/g, " ").trim();
    if (!text) return;
    const root = document.createElement("div");
    root.className = "pr-overlay";
    root.innerHTML = `
      <div class="pr-sheet" role="dialog" aria-modal="true" aria-label="练这句">
        <div class="pr-head"><b>练这句</b><button type="button" class="pr-x" aria-label="关闭">×</button></div>
        <div class="pr-body">
          <p class="pr-text">${esc(text)}</p>
          <div class="pr-flow"></div>
          <div class="pr-row">
            <button type="button" class="pr-demo">▶ 听示范</button>
            <button type="button" class="pr-slow">慢一点</button>
          </div>
          <button type="button" class="pr-rec">● 跟读</button>
          <p class="pr-status" role="status"></p>
          <div class="pr-result"></div>
        </div>
      </div>`;
    document.body.append(root);
    const $ = (s) => root.querySelector(s);
    ui = { root, $, text, audio, demoUrl: audio, player: new Audio(), rec: null, last: null, flow: null };
    root.addEventListener("click", (e) => { if (e.target === root) close(); });
    $(".pr-x").onclick = close;
    $(".pr-demo").onclick = () => demo(1);
    $(".pr-slow").onclick = () => demo(0.75);
    $(".pr-rec").onclick = () => ui.rec && !ui.rec.done && !ui.rec.ending ? stop() : start();
    document.addEventListener("keydown", onKey);
    loadFlow(ui);
  }

  function onKey(e) { if (e.key === "Escape") close(); }

  function close() {
    if (!ui) return;
    const r = ui.rec;
    if (r) { stopAudio(r); r.done = true; try { r.ws.close(); } catch {} }
    ui.player.pause();
    ui.root.remove();
    document.removeEventListener("keydown", onKey);
    ui = null;
  }

  const status = (t) => { if (ui) ui.$(".pr-status").textContent = t || ""; };

  // ---------- 语流标注 ----------
  async function loadFlow(u) {
    const r = await fetch("/api/practice/flow?text=" + encodeURIComponent(u.text)).then((x) => x.ok ? x.json() : null).catch(() => null);
    if (!r || ui !== u || !r.words.length) return;
    u.flow = r;
    const parts = [];
    r.words.forEach((w, i) => {
      parts.push(`<span class="pr-fw${w.weak ? " weak" : ""}"><b>${esc(w.text)}</b><i>${w.known ? "/" + esc(w.ipa) + "/" : ""}</i></span>`);
      const j = r.joins[i];
      if (j?.kind) parts.push(`<span class="pr-fj" title="${esc(j.label)}"><b>${j.linked ? "‿" : "·"}</b><small>${esc(j.label)}</small></span>`);
      else if (j) parts.push(`<span class="pr-fj${w.pause ? " pause" : ""}">${w.pause ? "<b>|</b>" : ""}</span>`);
    });
    const rules = r.rules.map((x) => `<li><b>${esc(x.label)}</b> ${esc(x.where.join("、"))}<br><span>${esc(x.explain)}</span></li>`).join("");
    u.$(".pr-flow").innerHTML = `<details><summary>连读、弱读标注</summary><div class="pr-fl">${parts.join("")}</div>
      <ul class="pr-rules">${rules || "<li>这句没有明显的连读、弱读。</li>"}</ul></details>`;
  }

  // ---------- 示范 ----------
  async function demo(rate) {
    const u = ui;
    if (!u) return;
    if (u.rec && !u.rec.done) return;
    if (!u.demoUrl) {
      status("生成示范…");
      try { u.demoUrl = (await post("/api/practice/tts", { text: u.text })).audio_url; }
      catch (e) { return status(e.message); }
      if (ui !== u) return;
      status("");
    }
    if (!u.demoUrl) return status("没生成出声音");
    u.player.pause();
    u.player.src = u.demoUrl;
    u.player.playbackRate = rate;
    u.player.play().catch(() => status("播放不了，请再点一次"));
  }

  // ---------- 跟读：麦克风 → 16kHz 16 位单声道，每 40ms 一包，边说边发给腾讯 ----------
  async function start() {
    const u = ui;
    if (!u) return;
    u.player.pause();
    status("连接中…");
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: false, autoGainControl: true } });
    } catch (e) { return status("拿不到麦克风：" + e.message); }
    let session;
    try { session = await post("/api/practice/session", { text: u.text }); }
    catch (e) { stream.getTracks().forEach((t) => t.stop()); return status(e.message); }
    if (ui !== u) { stream.getTracks().forEach((t) => t.stop()); return; }
    const ws = new WebSocket(session.url);
    ws.binaryType = "arraybuffer";
    const r = u.rec = { ws, stream, pcm: [], queue: [], ready: false };
    ws.onmessage = (ev) => onMessage(u, r, JSON.parse(ev.data));
    ws.onerror = () => status("连接出错");
    ws.onclose = () => { if (!r.done) { status("连接断开了，再试一次"); stopAudio(r); setBtn(u, false); } };
    const ctx = r.ctx = new AudioContext();
    await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" })));
    const src = ctx.createMediaStreamSource(stream), node = new AudioWorkletNode(ctx, "cap");
    const ratio = ctx.sampleRate / 16000;
    let carry = new Float32Array(0);
    node.port.onmessage = ({ data }) => {
      const buf = new Float32Array(carry.length + data.length); buf.set(carry); buf.set(data, carry.length);
      const n = Math.floor(buf.length / ratio), out = new Int16Array(n);
      for (let i = 0; i < n; i++) {
        const a = Math.floor(i * ratio), b = Math.floor((i + 1) * ratio);
        let s = 0;
        for (let j = a; j < b; j++) s += buf[j];
        out[i] = Math.max(-1, Math.min(1, s / (b - a))) * 32767;
      }
      carry = buf.slice(Math.floor(n * ratio));
      r.pcm.push(out); r.queue.push(out); flush(r);
    };
    src.connect(node); r.node = node; r.src = src;
    setBtn(u, true);
    status("在听…读完再点一下");
  }

  function flush(r) {
    if (!r.ready || r.ws.readyState !== 1) return;
    const total = r.queue.reduce((n, a) => n + a.length, 0);
    if (total < 640 && !r.ending) return;
    const all = new Int16Array(total);
    let o = 0;
    r.queue.forEach((a) => { all.set(a, o); o += a.length; });
    let i = 0;
    for (; i + 640 <= all.length; i += 640) r.ws.send(all.slice(i, i + 640).buffer);
    const rest = all.slice(i);
    if (r.ending && rest.length) { r.ws.send(rest.buffer); r.queue = []; } else r.queue = rest.length ? [rest] : [];
  }

  function stopAudio(r) {
    try { r.node?.disconnect(); r.src?.disconnect(); r.stream.getTracks().forEach((t) => t.stop()); } catch {}
    if (r.ctx && r.ctx.state !== "closed") r.ctx.close().catch(() => {});
  }

  function stop() {
    const u = ui, r = u?.rec;
    if (!r) return;
    stopAudio(r); r.ending = true; flush(r);
    if (r.ws.readyState === 1) r.ws.send(JSON.stringify({ type: "end" }));
    setBtn(u, false);
    status("打分中…");
  }

  function onMessage(u, r, m) {
    if (m.code !== 0) { r.done = true; stopAudio(r); setBtn(u, false); status(`评测出错：${m.message || m.code}`); try { r.ws.close(); } catch {} return; }
    if (!r.ready) { r.ready = true; flush(r); return; }
    if (m.final !== 1) return;
    r.done = true;
    try { r.ws.close(); } catch {}
    if (ui !== u) return;
    r.result = normalize(m.result) || {};
    r.audio = wavUrl(r.pcm);
    u.last = r;
    status("");
    setBtn(u, false);
    render(u, r);
  }

  function normalize(x) {
    if (!x) return null;
    if (typeof x === "string") { try { x = JSON.parse(x); } catch { return null; } }
    const map = { Mbtm: "MemBeginTime", Metm: "MemEndTime", Tag: "MatchTag" };
    const fix = (o) => Array.isArray(o) ? o.map(fix) : o && typeof o === "object" ? Object.fromEntries(Object.entries(o).map(([k, v]) => [map[k] || k, fix(v)])) : o;
    return fix(x);
  }

  function wavUrl(chunks) {
    const n = chunks.reduce((s, a) => s + a.length, 0), b = new DataView(new ArrayBuffer(44 + n * 2));
    const w = (o, s) => [...s].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0)));
    w(0, "RIFF"); b.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true);
    b.setUint32(24, 16000, true); b.setUint32(28, 32000, true); b.setUint16(32, 2, true); b.setUint16(34, 16, true); w(36, "data"); b.setUint32(40, n * 2, true);
    let o = 44;
    chunks.forEach((a) => a.forEach((v) => { b.setInt16(o, v, true); o += 2; }));
    return URL.createObjectURL(new Blob([b], { type: "audio/wav" }));
  }

  function setBtn(u, live) {
    const b = u.$(".pr-rec");
    b.classList.toggle("live", live);
    b.textContent = live ? "■ 读完了" : u.last ? "● 再读一遍" : "● 跟读";
  }

  // ---------- 结果 ----------
  // 句子、段落模式的分数都是 0–100（只有单词纠错模式是 0–1，这里不用）
  const scaleOf = () => 1;

  function render(u, r, sel = -1) {
    const x = r.result, k = scaleOf(x), words = (x.Words || []).filter((w) => w.MatchTag !== 5);
    const total = pct(x.SuggestedScore, k);
    const small = [["准确", pct(x.PronAccuracy, k)], ["流利", pct(x.PronFluency, 100)], ["完整", pct(x.PronCompletion, 100)]];
    const w = words[sel];
    let detail = "";
    if (w) {
      const ps = w.PhoneInfos || [];
      detail = `<div class="pr-detail"><p><b>${esc(w.Word)}</b>${TAG[w.MatchTag] ? ` · ${TAG[w.MatchTag]}` : ""}</p>` + (ps.length ? `<table class="pr-phones">${ps.map((p) => {
        const s = pct(p.PronAccuracy, k), ref = p.ReferencePhone, got = p.Phone;
        const notes = [TAG[p.MatchTag], ref && got && ref !== got ? `听成 /${esc(ipa(got, p.DetectedStress))}/` : "",
          p.Stress != null && p.Stress !== p.DetectedStress ? (p.Stress ? "该重读" : "不该重读") : ""].filter(Boolean).join(" · ");
        return `<tr><td class="ipa">/${esc(ipa(ref || got, p.Stress))}/</td><td>${esc(p.ReferenceLetter || "")}</td>
          <td><div class="pr-bar"><i class="${tone(s)}" style="width:${s ?? 0}%"></i></div></td><td class="n">${s == null ? "–" : Math.round(s)}</td><td class="note">${notes}</td></tr>`;
      }).join("")}</table>` : "") + (w.MemEndTime > w.MemBeginTime ? `<button type="button" class="pr-word-play">▶ 听我读的这个词</button>` : "") + "</div>";
    }
    u.$(".pr-result").innerHTML = `
      <div class="pr-scores"><div class="pr-total ${tone(total)}"><b>${total == null ? "–" : Math.round(total)}</b><span>总分</span></div>
        ${small.map(([n, v]) => `<div><b class="${tone(v)}">${v == null ? "–" : Math.round(v)}</b><span>${n}</span></div>`).join("")}</div>
      <p class="pr-hint">点一个词，看每个音读得怎么样</p>
      <div class="pr-words">${words.map((w, i) => {
        const s = pct(w.PronAccuracy, k);
        return `<button type="button" class="pr-w ${tone(s)}${w.MatchTag === 2 ? " miss" : ""}${w.MatchTag === 1 ? " extra" : ""}${i === sel ? " sel" : ""}" data-i="${i}">${esc(w.Word)}<small>${s == null ? TAG[w.MatchTag] || "–" : Math.round(s)}</small></button>`;
      }).join("")}</div>
      ${detail}
      <div class="pr-row"><button type="button" class="pr-mine">▶ 听我读的</button><button type="button" class="pr-demo2">▶ 再听示范</button></div>`;
    u.$(".pr-result").querySelectorAll(".pr-w").forEach((b) => b.onclick = () => render(u, r, +b.dataset.i === sel ? -1 : +b.dataset.i));
    u.$(".pr-mine").onclick = () => play(u, r.audio);
    u.$(".pr-demo2").onclick = () => demo(1);
    const wp = u.$(".pr-word-play");
    if (wp) wp.onclick = () => play(u, r.audio, w.MemBeginTime / 1000, w.MemEndTime / 1000);
  }

  function play(u, src, from = 0, to = null) {
    const a = u.player;
    a.pause();
    a.src = src;
    a.playbackRate = 1;
    const go = () => {
      a.currentTime = from;
      a.play().catch(() => {});
      if (to != null) {
        const t = () => { if (a.currentTime >= to) { a.pause(); a.removeEventListener("timeupdate", t); } };
        a.addEventListener("timeupdate", t);
      }
    };
    if (a.readyState >= 1) go(); else a.addEventListener("loadedmetadata", go, { once: true });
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
        else if (!["IMG", "BUTTON", "AUDIO"].includes(c.nodeName) && !c.classList?.contains("thumbs")) walk(c);
      }
    };
    walk(line.querySelector(".user-text") || line);
    const text = parts.join("").replace(/\s+/g, " ").trim();
    return text && !CJK.test(text) && /[A-Za-z]{2}/.test(text) ? { text, audio: null } : null;
  }

  window.Practice = { open, close, fromReply, fromUser };
})();
