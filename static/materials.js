// 学习资料：用户提供课程文稿、字幕或录音 → AI 备课 → 看视频时围绕资料提问。
// 依赖 app.js 里的 h / $ / api / jsonBody / toast / encodeWav / showTab / openConversation / openGapFromRecord。

const mat = { current: null, title: "", formOpen: false, scrollTo: null, pollTimer: null, method: "text" };

// 资料页里的下一层：资料详情、新建资料（顶栏变返回、标题换成这一层，见 app.js 的 subLevel）
function materialSubLevel() {
  if (mat.current != null) return { title: mat.title || "资料", back: closeMaterial };
  if (mat.formOpen) return { title: "新建资料", back: closeMaterialForm, confirm: materialDraftFilled() ? confirmMaterialBack : null };
  return null;
}
function closeMaterial() {
  mat.current = null;
  loadMaterials();
  setTopbar();
  return true;
}
function materialDraftFilled() {
  return [...$("#mat-form").querySelectorAll("input, textarea")]
    .some(el => el.type === "file" ? el.files.length : el.value.trim());
}
async function confirmMaterialBack() {
  return !!await chooseDialog("放弃这份资料？填的内容不会保存", [
    { label: "放弃", value: true, class: "btn-danger" }, { label: "继续填写", value: null }
  ]);
}
function closeMaterialForm() {
  mat.formOpen = false;
  $("#mat-form").replaceChildren();
  loadMaterials();
  setTopbar();
  return true;
}
const MAT_STATUS = { transcribing: "转写中", preparing: "AI 备课中", ready: "已备好", failed: "出错了" };
const MAT_KIND = { text: "粘贴文字", subtitle: "字幕/文本文件", pdf: "PDF", word: "Word", image: "图片", audio: "音频/录屏" };
const MAX_IMAGES = 20;
const MAX_MEDIA_MB = 200;
const MAX_MEDIA_MIN = 30;
const CHUNK_SECONDS = 60;

function describeMaterialStatus(m) {
  if (m.status === "transcribing" && m.progress) return `转写中 ${m.progress.done}/${m.progress.total}`;
  return MAT_STATUS[m.status] || m.status;
}

// ---------- 列表 ----------

async function loadMaterials() {
  const epoch = navigationEpoch;
  clearTimeout(mat.pollTimer);
  if (materialSubLevel() && !parentPreview && currentPage === "materials") rememberParent(null, true);
  if (mat.current != null) return renderMaterialDetail();
  $("#mat-detail-view").classList.add("hidden");
  $("#mat-form-view").classList.toggle("hidden", !mat.formOpen);
  $("#mat-list-view").classList.toggle("hidden", mat.formOpen);
  if (mat.formOpen) return;
  let list;
  try { list = await withSkeleton($("#mat-list"), 4, api("/api/materials")); }
  catch (err) {
    if (epoch === navigationEpoch && !mat.formOpen && mat.current == null) listLoadFailed($("#mat-list"), err, loadMaterials);
    return;
  }
  if (epoch !== navigationEpoch || mat.formOpen || mat.current != null) return;
  $("#mat-list").replaceChildren(...list.map((m) =>
    h("li", { onclick: () => openMaterial(m.id) },
      h("div", {}, m.title),
      h("div", { class: "sub" },
        [m.source_note, MAT_KIND[m.kind], m.gap_count ? `${m.gap_count} 个 GAP` : null, m.created_at.slice(0, 10)].filter(Boolean).join(" · "),
        m.status !== "ready" ? h("span", { class: `badge ${m.status === "failed" ? "" : "badge-wait"}` }, describeMaterialStatus(m)) : null))));
  if (!list.length) {
    $("#mat-list").append(h("div", { class: "empty" }, "还没有资料。点「＋ 新建资料」，把一期课程的文稿或字幕交给 AI 备课。"));
  }
  if (list.some((m) => m.status === "transcribing" || m.status === "preparing")) {
    mat.pollTimer = setTimeout(loadMaterials, 2500);
  }
}

function openMaterial(id, seg = null) {
  if (currentPage === "materials" && !parentPreview && !materialSubLevel()) rememberParent();
  mat.entering = mat.current !== id;
  mat.current = id;
  mat.title = "";
  mat.scrollTo = seg;
  if (currentPage !== "materials") showPage("materials");
  else loadMaterials();
}

// ---------- 新建 ----------

$("#mat-new-btn").addEventListener("click", () => {
  rememberParent();
  mat.formOpen = true;
  renderMaterialForm();
  loadMaterials();
  setTopbar();
  enterSubpage();
});

function renderMaterialForm() {
  const title = h("input", { placeholder: "标题（必填），如：XX 博主 第 12 期 · 拒绝邀约" });
  const source = h("input", { placeholder: "来源说明（可选）：博主、第几期" });
  const link = h("input", { placeholder: "原视频链接（可选，只用来回去重看）" });
  const body = h("div", { class: "mat-body" });
  const submit = h("button", { class: "primary" }, "交给 AI 备课");
  const tabs = h("div", { class: "mat-tabs" });
  let input = null;

  const methods = {
    text: ["粘贴文字（推荐）", () => (input = h("textarea", {
      class: "answer-input", rows: "8",
      placeholder: "粘贴这期课程的文稿或字幕。\n带时间的字幕（如 [03:25] 开头，或 SRT 格式）会保留时间，提问时 AI 能告诉你大概在哪。",
    }))],
    file: ["文件（字幕 / 文本 / PDF / Word）", () => (input = h("input", { type: "file", accept: ".srt,.vtt,.txt,.md,.pdf,.docx,.doc,text/plain" }))],
    image: ["图片 / 拍照", () => (input = h("input", { type: "file", accept: "image/*", multiple: "" }))],
    media: ["音频 / 录屏", () => (input = h("input", { type: "file", accept: "audio/*,video/*" }))],
  };
  const hints = {
    text: "推荐：最快、最准，也不花转写费用。",
    file: "支持 .srt / .vtt 字幕（保留时间）、.txt 文稿（2MB 以内），以及 PDF、Word（.docx，20MB 以内）。扫描版 PDF 读不出文字。",
    image: `报纸、书页、讲义的照片或截图，一次最多 ${MAX_IMAGES} 张，按选择的顺序排。AI 先把图里的文字抄下来，再备课。`,
    media: `限 ${MAX_MEDIA_MIN} 分钟、${MAX_MEDIA_MB}MB 以内。系统先在浏览器里提取声音，再转成文字，30 分钟的课大约要一分钟。原音频会保留，记下 GAP 时自动截出原句的原声，复习时播放。`,
  };
  const choose = (key) => {
    mat.method = key;
    tabs.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.key === key));
    body.replaceChildren(methods[key][1](), h("p", { class: "muted" }, hints[key]));
  };
  tabs.append(...Object.entries(methods).map(([key, [label]]) =>
    h("button", { type: "button", "data-key": key, onclick: () => choose(key) }, label)));
  choose(mat.method);

  submit.addEventListener("click", async () => {
    if (!title.value.trim()) return toast("先给资料起个标题");
    const form = new FormData();
    form.append("title", title.value);
    form.append("source_note", source.value);
    form.append("link", link.value);
    submit.disabled = true;
    try {
      let res;
      if (mat.method === "media") {
        const file = input.files[0];
        if (!file) throw new Error("选择一个音频或录屏文件");
        submit.textContent = "正在读取声音…";
        const chunks = await mediaToChunks(file);
        chunks.forEach((c, i) => form.append("chunks", c, `${i}.wav`));
        submit.textContent = "上传中…";
        res = await api("/api/materials/audio", { method: "POST", body: form });
      } else if (mat.method === "image") {
        if (!input.files.length) throw new Error("选择一张或几张图片");
        submit.textContent = "上传中…";
        await appendImages(form, [...input.files]);
        res = await api("/api/materials/images", { method: "POST", body: form });
      } else {
        if (mat.method === "text") {
          if (!input.value.trim()) throw new Error("粘贴资料文字");
          form.append("text", input.value);
        } else {
          if (!input.files[0]) throw new Error("选择一个字幕、文本、PDF 或 Word 文件");
          form.append("file", input.files[0]);
        }
        res = await api("/api/materials", { method: "POST", body: form });
      }
      mat.formOpen = false;
      $("#mat-form").replaceChildren();
      openMaterial(res.id);
    } catch (err) {
      toast(err.message, 5000);
      submit.disabled = false;
      submit.textContent = "交给 AI 备课";
    }
  });

  $("#mat-form").replaceChildren(h("div", { class: "card mat-new" },
    title, source, link, tabs, body,
    h("div", { class: "actions" }, submit, h("button", { onclick: () => returnFromSubpage() }, "取消"))));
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
  $("#mat-form-view").classList.add("hidden");
  const view = $("#mat-detail-view");
  view.classList.remove("hidden");
  if (mat.title !== m.title) { mat.title = m.title; setTopbar(); }
  if (mat.entering) { mat.entering = false; enterSubpage(); }

  const ready = m.status === "ready";
  const processing = m.status === "transcribing" || m.status === "preparing";
  const notes = m.notes || {};
  const sec = (title, ...children) => h("div", { class: "mat-section" }, h("h3", {}, title), ...children);

  view.replaceChildren(...[
    h("div", { class: "muted" }, [m.source_note, MAT_KIND[m.kind], `${m.segments.length} 段`].filter(Boolean).join(" · ")),
    !ready ? h("div", { class: "notice" },
      processing ? `${describeMaterialStatus(m)}…文字资料现在就能用，备课笔记稍后补上；音频、图片要等识别完` : `出错了：${m.error || "未知原因"}`,
      m.status === "failed" ? h("button", { onclick: () => retryMaterial(m.id) }, "重试") : null) : null,
    h("div", { class: "actions" },
      h("button", { class: "primary", disabled: m.status === "failed" ? "" : null, onclick: () => startMaterialChat(m.id, "discuss", m.title) }, "陪我聊"),
      h("button", { disabled: m.status === "failed" ? "" : null, onclick: () => startMaterialChat(m.id, "ask", m.title) }, "我来问"),
      m.link ? h("button", { onclick: () => window.open(m.link, "_blank") }, "回原视频重看 ↗") : null,
      h("button", { class: "btn-bad", onclick: () => deleteMaterial(m) }, "删除")),
    h("p", { class: "muted" }, "「陪我聊」：AI 读过这份资料，先开个头，围绕它用英语和你聊。"
      + "「我来问」：看的时候遇到问题，用一句话描述上下文就行，比如“博主讲 swamped 后面那个例句是什么意思”。"
      + "都是语音对话，随时可以切回打字；在别的对话里，也可以点 ＋ 或「📄 资料」附上这份资料。"),
    m.conversations.length ? sec(`之前的提问（${m.conversations.length}）`,
      ...m.conversations.map((c) => h("button", { class: "ghost small-link", onclick: () => openConversationFromGap(c.id) },
        `${c.created_at.slice(0, 16).replace("T", " ")} 的提问 ›`))) : null,
    m.gaps.length ? sec(`从这份资料记下的 GAP（${m.gaps.length}）`,
      ...m.gaps.map((g) => h("button", { class: "record-item", onclick: () => openGapFromRecord({ unit: g.unit.display, gap_id: g.id }) },
        `${g.unit.display}（${g.gap_type}）`))) : null,
    m.images?.length ? sec(`原图（${m.images.length}）`, h("div", { class: "mat-images" },
      ...m.images.map((url, i) => h("a", { href: url, target: "_blank" }, h("img", { src: url, alt: `图 ${i + 1}`, loading: "lazy" }))))) : null,
    notes.summary ? sec("备课笔记", h("p", {}, notes.summary),
      notes.sections?.length ? h("ul", {}, ...notes.sections.map((s) => h("li", {}, h("span", { class: "muted" }, `${s.pos}　`), s.title))) : null) : null,
    notes.expressions?.length ? sec(`讲到的表达（${notes.expressions.length}）`,
      h("ul", { class: "mat-expr" }, ...notes.expressions.map((e) => h("li", {},
        h("b", {}, e.text), e.meaning ? `：${e.meaning}` : "",
        e.quote ? h("div", { class: "muted" }, `“${e.quote}”${e.pos ? "　" + e.pos : ""}`) : null)))) : null,
    m.segments.length ? sec("原文", ...m.segments.map((s, i) =>
      h("div", { class: "seg", id: `seg-${i}` }, h("span", { class: "seg-label" }, s.label), h("span", {}, s.text)))) : null,
  ].filter(Boolean));

  if (mat.scrollTo != null) {
    const el = $(`#seg-${mat.scrollTo}`);
    if (el) {
      el.classList.add("highlight");
      el.scrollIntoView({ block: "center" });
    }
    mat.scrollTo = null;
  }
  if (processing) mat.pollTimer = setTimeout(() => mat.current === id && renderMaterialDetail(), 2000);
}

// 从资料页开始：陪我聊直接进入全屏语音对话、AI 先开口；我来问打开文字对话，资料先挂上，发第一句时才创建对话
async function startMaterialChat(id, mode, title) {
  // 陪我聊：回到 Iris，她读过资料先开口；我来问：打字页里挂上资料，描述想问的地方
  unlockAudio();
  showPage(mode === "discuss" ? "home" : "chat");
  if (mode === "discuss") await wakeIris();
  await useMaterial(id, title, mode);
}

async function retryMaterial(id) {
  await api(`/api/materials/${id}/retry`, { method: "POST" });
  setTimeout(renderMaterialDetail, 500);
}

async function deleteMaterial(m) {
  const audio = m.kind === "audio" ? "原音频和从中截下的原声片段会一起删除；" : "";
  if (!(await chooseDialog(`删除资料「${m.title}」？\n\n${audio}用它记下的 GAP 和对话都会保留（只留文字），不再关联这份资料。`,
    [{ label: "删除", value: true, class: "btn-danger" }, { label: "取消", value: null }]))) return;
  await api(`/api/materials/${m.id}`, { method: "DELETE" });
  toast("已删除");
  if (mat.current === m.id && currentPage === "materials") returnFromSubpage();
}
