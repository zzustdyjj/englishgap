// 资料页：上传文件（PDF / Word / 文本 / 字幕 / 音频 / 视频）→ 服务器转成文字 → 之后在对话里 @ 它来聊。
// 列表按上传日期分组；太长的文件服务器按顺序切成几份（每份约 5 万 token），列表里收在一起显示。
// 依赖 app.js 里的 h / $ / api / jsonBody / toast / chooseDialog / setTopbar / presentSubpage 等。

const mat = { current: null, title: "", scrollTo: null, pollTimer: null, uploads: [], watch: new Map(), loaded: false };

// 资料页里的下一层：资料详情（顶栏变返回、标题换成这一层，见 app.js 的 subLevel）
function materialSubLevel() {
  if (mat.current != null) return { title: mat.title || "资料", back: closeMaterial };
  return null;
}
function closeMaterial() {
  mat.current = null;
  const from = mat.from;
  mat.from = null;
  // 从别的页面（对话里的资料标签、GAP 的原始语境…）点进来的：返回回到那个页面原来的位置
  if (from) { returnToOrigin(from); return true; }
  loadMaterials();
  setTopbar();
  return true;
}
const MAT_STATUS = { processing: "处理中", transcribing: "转写中", preparing: "处理中", ready: "可以用了", failed: "出错了" };
const MAT_KIND = { text: "文本", subtitle: "字幕", pdf: "PDF", word: "Word", image: "图片", audio: "音频", video: "视频" };
const MAT_ICON = { text: "📃", subtitle: "💬", pdf: "📄", word: "📝", image: "🖼️", audio: "🎧", video: "🎬" };
const MAX_IMAGES = 20;
const MAX_MEDIA_MB = 200;
const MAX_MEDIA_MIN = 30;
const CHUNK_SECONDS = 60;
const MAT_ACCEPT = ".pdf,.docx,.doc,.txt,.md,.srt,.vtt,audio/*,video/*,.mp3,.m4a,.wav,.aac,.ogg,.opus,.flac,.amr,.mp4,.mov,.m4v,.mkv,.webm,.avi,.3gp";

function describeMaterialStatus(m) {
  const p = m.progress;
  if ((m.status === "processing" || m.status === "transcribing") && p) {
    if (p.stage && p.total) return `${p.stage} ${p.done}/${p.total}`;
    if (p.stage) return `${p.stage}…`;
    if (p.total) return `转写中 ${p.done}/${p.total}`;
  }
  return MAT_STATUS[m.status] || m.status;
}
const matBusy = (m) => ["processing", "transcribing", "preparing"].includes(m.status);

// 一份资料的大小：页数、时长；文字文件不写
function materialSize(m) {
  const label = m.part_label || "";
  const pages = label.match(/^第 (\d+)(?:–(\d+))? 页$/);
  if (pages && !m.part_total) return `${pages[2] ? Number(pages[2]) - Number(pages[1]) + 1 : 1} 页`;
  const clock = label.match(/^0:00–(.+)$/);
  if (clock && !m.part_total) return clock[1];
  return label;
}

// ---------- 列表 ----------

async function loadMaterials() {
  const epoch = navigationEpoch;
  clearTimeout(mat.pollTimer);
  if (mat.current != null) return renderMaterialDetail();
  $("#mat-detail-view").classList.add("hidden");
  $("#mat-list-view").classList.remove("hidden");
  let list;
  try { list = await (mat.loaded ? api("/api/materials") : withSkeleton($("#mat-list"), 4, api("/api/materials"))); }
  catch (err) {
    if (epoch === navigationEpoch && mat.current == null) listLoadFailed($("#mat-list"), err, loadMaterials);
    return;
  }
  if (epoch !== navigationEpoch || mat.current != null) return;
  mat.loaded = true;
  noticeFinished(list);
  renderMaterialList(list);
  if (list.some(matBusy)) mat.pollTimer = setTimeout(loadMaterials, 2500);
}

// 处理完了提示一声；切成了几份要明确告诉用户
function noticeFinished(list) {
  for (const [id, title] of mat.watch) {
    const m = list.find((x) => x.id === id);
    if (!m || matBusy(m)) continue;
    mat.watch.delete(id);
    if (m.status === "failed") toast(`「${title}」没处理成功：${m.error || "未知原因"}`, 5000);
    else if (m.part_total > 1) toast(`「${title}」比较长，已按顺序分成 ${m.part_total} 份`, 5000);
    else toast(`「${title}」可以用了`);
  }
}

const dayKey = (iso) => iso.slice(0, 10);
function dayHeading(day) {
  const [y, mo, d] = day.split("-").map(Number);
  const label = `${mo} 月 ${d} 日`;
  return y === new Date().getFullYear() ? label : `${y} 年 ${label}`;
}

function renderMaterialList(list) {
  const box = $("#mat-list");
  const rows = [];
  // 正在上传的放在最上面
  for (const u of mat.uploads) {
    rows.push(h("li", { class: "mat-row uploading" },
      h("span", { class: "mat-icon", "aria-hidden": "true" }, MAT_ICON[u.kind] || "📄"),
      h("div", { class: "mat-main" }, h("div", { class: "mat-title" }, u.name),
        h("div", { class: "mat-meta" }, u.error ? h("span", { class: "mat-bad" }, u.error) : `上传中 ${u.pct}%`),
        !u.error && h("div", { class: "mat-bar" }, h("i", { style: `width:${u.pct}%` }))),
      u.error ? h("button", { class: "ghost small", type: "button",
        onclick: () => { mat.uploads = mat.uploads.filter((x) => x !== u); loadMaterials(); } }, "知道了")
        : h("button", { class: "ghost small", type: "button", onclick: () => cancelUpload(u) }, "取消")));
  }
  // 同一个文件切成的几份收在一起
  const groups = new Map();
  for (const m of list) {
    const key = m.group_key ? `g:${m.group_key}` : `m:${m.id}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(m);
  }
  let day = null;
  for (const items of groups.values()) {
    items.sort((a, b) => (a.part_no || 0) - (b.part_no || 0));
    const first = items[0], d = dayKey(first.created_at);
    if (d !== day) { day = d; rows.push(h("li", { class: "mat-day" }, dayHeading(d))); }
    if (items.length > 1) {
      // 一张卡：上面是文件名和“分成了几份”，下面一行一份，点哪份看哪份
      const name = first.title.replace(/（\d+\/\d+）$/, "");
      rows.push(h("li", { class: "mat-row mat-group" },
        h("div", { class: "mat-group-head" },
          h("span", { class: "mat-icon", "aria-hidden": "true" }, MAT_ICON[first.kind] || "📄"),
          h("div", { class: "mat-main" }, h("div", { class: "mat-title" }, name),
            h("div", { class: "mat-meta" }, `${MAT_KIND[first.kind] || ""} · 太长了，已按顺序分成 ${items.length} 份`)),
          h("button", { class: "ghost small", type: "button", onclick: () => deleteMaterialGroup(first.group_key, name, items.length) }, "删除")),
        h("div", { class: "mat-parts" }, ...items.map((m) => h("button", { type: "button", class: "mat-part", onclick: () => openMaterial(m.id) },
          h("span", { class: "mat-part-no" }, `第 ${m.part_no} 份`),
          h("span", { class: "mat-part-label" }, m.part_label || ""),
          m.used_in ? h("span", { class: "mat-part-used" }, `用过 ${m.used_in} 次`) : null)))));
    } else rows.push(materialRow(first));
  }
  box.replaceChildren(...rows);
  if (!rows.length) box.append(h("div", { class: "empty" }, "还没有资料。上传一份 PDF、Word、文本、音频或视频，处理好以后就能在对话里 @ 它来聊。"));
}

function materialRow(m) {
  const meta = [
    MAT_KIND[m.kind],
    materialSize(m),
    m.status === "ready" && m.used_in ? `在 ${m.used_in} 个对话里用过` : null,
  ].filter(Boolean).join(" · ");
  const status = m.status === "ready" ? null
    : h("span", { class: `mat-status ${m.status === "failed" ? "bad" : "wait"}` }, m.status === "failed" ? "出错了" : describeMaterialStatus(m));
  return h("li", { class: "mat-row", onclick: () => openMaterial(m.id) },
    h("span", { class: "mat-icon", "aria-hidden": "true" }, MAT_ICON[m.kind] || "📄"),
    h("div", { class: "mat-main" },
      h("div", { class: "mat-title" }, m.title),
      h("div", { class: "mat-meta" }, meta, status),
      m.status === "failed" && m.error && h("div", { class: "mat-meta mat-bad" }, m.error)),
    matBusy(m) ? h("button", { class: "ghost small", type: "button", onclick: (e) => { e.stopPropagation(); cancelProcessing(m); } }, "取消") : null);
}

function openMaterial(id, seg = null) {
  if (currentPage === "materials" && !materialSubLevel() && !$("#mat-list-view").classList.contains("hidden")) rememberParentScroll();
  if (currentPage !== "materials") mat.from = captureOrigin();
  else if (mat.current == null) mat.from = null;
  mat.entering = mat.current !== id;
  mat.current = id;
  mat.title = "";
  mat.scrollTo = seg;
  if (currentPage !== "materials") showPage("materials");
  else loadMaterials();
}

// ---------- 上传：分片传给服务器（每片 8MB），视频也不在手机上解码 ----------

$("#mat-upload-btn").addEventListener("click", () => $("#mat-file").click());
$("#mat-file").setAttribute("accept", MAT_ACCEPT);
$("#mat-file").addEventListener("change", async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  if (files.length && (await confirmUpload(files))) for (const f of files) uploadMaterial(f);
});

const fmtBytes = (n) => (n >= 1 << 20 ? `${(n / (1 << 20)).toFixed(n >= 10 << 20 ? 0 : 1)}MB` : `${Math.max(1, Math.round(n / 1024))}KB`);
// 选好文件先确认一次：处理要用模型（扫描页识别、转写），点错了会白花时间和钱
function confirmUpload(files) {
  const total = files.reduce((a, f) => a + f.size, 0);
  const body = h("div", { class: "up-confirm" },
    h("ul", { class: "up-files" }, ...files.map((f) => h("li", {},
      h("span", { class: "mat-icon", "aria-hidden": "true" }, MAT_ICON[guessKind(f.name, f.type || "")] || "📄"),
      h("span", { class: "up-name" }, f.name),
      h("span", { class: "up-size" }, fmtBytes(f.size))))),
    h("p", { class: "muted" }, total > 20 << 20
      ? "文件比较大。扫描的书、长音频处理起来要花不少时间和费用，确认是要用的再传。上传和处理途中都可以取消。"
      : files.some((f) => ["pdf", "audio", "video"].includes(guessKind(f.name, f.type || "")))
        ? "音频、视频要转写，扫描版 PDF 要逐页识别，都会用到模型。确认是要用的再传，途中可以取消。"
        : "上传后服务器会把它转成文字，途中可以取消。"));
  return chooseDialog(body, [{ label: "取消", value: false }, { label: "上传并处理", value: true, class: "primary" }],
    { title: files.length > 1 ? `上传并处理这 ${files.length} 个文件？` : "上传并处理？" });
}

function guessKind(name, type) {
  const ext = (name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  if (ext === ".pdf") return "pdf";
  if (ext === ".docx" || ext === ".doc") return "word";
  if ([".srt", ".vtt"].includes(ext)) return "subtitle";
  if ([".txt", ".md"].includes(ext)) return "text";
  if (type.startsWith("video/") || [".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".3gp"].includes(ext)) return "video";
  return "audio";
}

const listShown = () => currentPage === "materials" && mat.current == null;

async function uploadMaterial(file) {
  const u = { name: file.name, kind: guessKind(file.name, file.type || ""), pct: 0, error: "", ctrl: new AbortController(), uid: null, cancelled: false };
  const signal = u.ctrl.signal;
  mat.uploads.push(u);
  if (listShown()) loadMaterials();
  try {
    const start = await api("/api/materials/uploads", { ...jsonBody("POST", { filename: file.name, size: file.size }), signal });
    u.uid = start.upload_id;
    if (u.cancelled) return cancelUpload(u);
    const step = start.slice;
    for (let off = 0; off < file.size; off += step) {
      for (let tries = 1; ; tries++) {
        try {
          await api(`/api/materials/uploads/${start.upload_id}?offset=${off}`, { method: "PUT", body: file.slice(off, off + step), signal });
          break;
        } catch (err) {
          if (u.cancelled || tries >= 3) throw err; // 网络抖一下：同一片重传，服务器会跳过已经收到的
          await new Promise((r) => setTimeout(r, 1200 * tries));
        }
      }
      if (u.cancelled) return;
      u.pct = Math.min(99, Math.round(((off + step) / file.size) * 100));
      if (listShown()) renderUploadProgress(u);
    }
    const m = await api(`/api/materials/uploads/${start.upload_id}/finish`, { method: "POST", signal });
    if (u.cancelled) { api(`/api/materials/${m.id}`, { method: "DELETE" }).catch(() => {}); return; } // 正好传完才点的取消：连同刚开始的处理一起删
    mat.watch.set(m.id, m.title);
    mat.uploads = mat.uploads.filter((x) => x !== u);
  } catch (err) {
    if (u.cancelled) return;
    u.error = err.message || "上传失败";
  }
  if (listShown()) loadMaterials();
  else if (u.error) toast(`「${u.name}」${u.error}`, 5000);
}

// 上传途中取消：停掉正在传的那一片，让服务器删掉收到的半截
function cancelUpload(u) {
  u.cancelled = true;
  u.ctrl.abort();
  if (u.uid) api(`/api/materials/uploads/${u.uid}`, { method: "DELETE" }).catch(() => {});
  mat.uploads = mat.uploads.filter((x) => x !== u);
  toast(`已取消上传「${u.name}」`);
  if (listShown()) loadMaterials();
}

// 处理途中取消：删掉这份资料，服务器发现它没了就不再接着识别、转写
async function cancelProcessing(m) {
  if (!(await chooseDialog(`停止处理「${m.title}」？\n\n已经处理的部分不会保留，要用的话得重新上传。`,
    [{ label: "继续处理", value: false }, { label: "停止并删除", value: true, class: "btn-danger" }]))) return;
  mat.watch.delete(m.id);
  try { await api(`/api/materials/${m.id}`, { method: "DELETE" }); toast("已停止处理"); }
  catch (err) { toast(err.message || "没停下来，再试一次"); }
  loadMaterials();
}
// 只改进度条，不整页重画（上传期间列表还在轮询）
function renderUploadProgress(u) {
  const i = mat.uploads.indexOf(u);
  const row = $("#mat-list").querySelectorAll(".mat-row.uploading")[i];
  if (!row) return loadMaterials();
  row.querySelector(".mat-meta").textContent = `上传中 ${u.pct}%`;
  row.querySelector(".mat-bar i").style.width = `${u.pct}%`;
}

// 照片先缩小到长边 2000 像素以内再上传：省流量，抄文字也够清楚
async function shrinkImage(file, max = 2000) {
  if (file.type === "image/gif" || !window.createImageBitmap) return file;
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap) return file;
  const scale = Math.min(1, max / Math.max(bitmap.width, bitmap.height));
  if (scale === 1 && file.size < 3e6) return file;
  const canvas = h("canvas", { width: Math.round(bitmap.width * scale), height: Math.round(bitmap.height * scale) });
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  return (await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88))) || file;
}

async function appendImages(form, files) {
  if (files.length > MAX_IMAGES) throw new Error(`一份资料最多 ${MAX_IMAGES} 张图片，请分成几份`);
  for (const [i, f] of files.entries()) form.append("images", await shrinkImage(f), `${i + 1}.jpg`);
}

// 在浏览器里把音频或录屏的声音解码成 16kHz 单声道，再切成 1 分钟一段的 WAV
async function mediaToChunks(file) {
  if (file.size > MAX_MEDIA_MB * 1024 * 1024) throw new Error(`文件超过 ${MAX_MEDIA_MB}MB，请剪短一些，或改为粘贴文稿`);
  const Ctx = window.OfflineAudioContext || window.webkitOfflineAudioContext;
  if (!Ctx) throw new Error("这个浏览器不支持读取音频，请改为粘贴文稿");
  const ctx = new Ctx(1, 16000, 16000); // 解码时会重采样到 16kHz
  let audio;
  try {
    audio = await ctx.decodeAudioData(await file.arrayBuffer());
  } catch {
    throw new Error("这个文件读不出声音。换成 mp3、m4a 或 mp4 试试，或者改为粘贴文稿");
  }
  if (audio.duration > MAX_MEDIA_MIN * 60) throw new Error(`时长超过 ${MAX_MEDIA_MIN} 分钟，请剪短一些，或分成几份资料`);
  // 就地混成单声道（写回第一个声道），不再另开一份数组：30 分钟的声音能省一百多 MB，手机上不容易崩
  const n = audio.length;
  const mono = audio.getChannelData(0);
  const k = audio.numberOfChannels;
  for (let c = 1; c < k; c++) {
    const ch = audio.getChannelData(c);
    for (let i = 0; i < n; i++) mono[i] += ch[i];
  }
  if (k > 1) for (let i = 0; i < n; i++) mono[i] /= k;
  const step = CHUNK_SECONDS * audio.sampleRate;
  const chunks = [];
  for (let i = 0; i < n; i += step) chunks.push(encodeWav(mono.subarray(i, i + step), audio.sampleRate));
  return chunks;
}

// ---------- 详情 ----------

async function renderMaterialDetail() {
  clearTimeout(mat.pollTimer);
  const id = mat.current;
  let m;
  try {
    m = await api(`/api/materials/${id}`);
  } catch (err) {
    if (mat.current !== id || currentPage !== "materials") return;
    resetSubNavigation();
    toast(err.message);
    return closeMaterial();
  }
  if (mat.current !== id || currentPage !== "materials") return;
  $("#mat-list-view").classList.add("hidden");
  const view = $("#mat-detail-view");
  view.classList.remove("hidden");
  if (mat.title !== m.title) { mat.title = m.title; setTopbar(); }
  if (mat.entering) { mat.entering = false; presentSubpage(); }

  const busy = matBusy(m);
  const sec = (title, ...children) => h("div", { class: "mat-section" }, h("h3", {}, title), ...children);
  view.replaceChildren(...[
    h("div", { class: "muted" }, [MAT_KIND[m.kind], m.part_total ? `第 ${m.part_no}/${m.part_total} 份 · ${m.part_label}` : materialSize(m),
      m.filename && m.filename !== m.title ? m.filename : null, m.created_at.slice(0, 10)].filter(Boolean).join(" · ")),
    busy ? h("div", { class: "notice" }, `${describeMaterialStatus(m)}，处理好以后就能在对话里 @ 它`) : null,
    m.status === "failed" ? h("div", { class: "notice" }, `出错了：${m.error || "未知原因"}。可以删掉后重新上传。`) : null,
    h("div", { class: "actions" }, h("button", { class: "btn-bad", type: "button", onclick: () => deleteMaterial(m) }, "删除")),
    m.conversations.length ? sec(`用过它的对话（${m.conversations.length}）`,
      ...m.conversations.map((c) => h("button", { class: "ghost small-link", type: "button", onclick: () => openConversationFromGap(c.id) },
        `${c.title || c.created_at.slice(0, 16).replace("T", " ")} ›`))) : null,
    m.images?.length ? sec(`原图（${m.images.length}）`, h("div", { class: "mat-images" },
      ...m.images.map((url, i) => h("a", { href: url, target: "_blank" }, h("img", { src: url, alt: `图 ${i + 1}`, loading: "lazy" }))))) : null,
    m.segments.length ? sec("原文", ...m.segments.map((s, i) =>
      h("div", { class: "seg", id: `seg-${i}` }, s.label && h("span", { class: "seg-label" }, s.label), h("span", {}, s.text)))) : null,
  ].filter(Boolean));

  if (mat.scrollTo != null) {
    const el = $(`#seg-${mat.scrollTo}`);
    if (el) { el.classList.add("highlight"); el.scrollIntoView({ block: "center" }); }
    mat.scrollTo = null;
  }
  if (busy) mat.pollTimer = setTimeout(() => mat.current === id && renderMaterialDetail(), 2000);
}

async function deleteMaterial(m) {
  const extra = m.kind === "audio" || m.kind === "video" ? "\n\n存下的音频会一起删除。" : "";
  if (!(await chooseDialog(`删除「${m.title}」？${extra}\n\n用过它的对话会保留，只是不再关联这份资料。`,
    [{ label: "删除", value: true, class: "btn-danger" }, { label: "取消", value: null }]))) return;
  await api(`/api/materials/${m.id}`, { method: "DELETE" });
  toast("已删除");
  if (mat.current === m.id && currentPage === "materials") returnFromSubpage();
  else loadMaterials();
}

async function deleteMaterialGroup(key, name, n) {
  if (!(await chooseDialog(`删除「${name}」的全部 ${n} 份？\n\n用过它们的对话会保留，只是不再关联这些资料。`,
    [{ label: "全部删除", value: true, class: "btn-danger" }, { label: "取消", value: null }]))) return;
  await api(`/api/materials/group/${key}`, { method: "DELETE" });
  toast("已删除");
  loadMaterials();
}
