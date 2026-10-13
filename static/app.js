// Personal English Agent 前端：原生 JS，无构建步骤。

const $ = (sel) => document.querySelector(sel);

// 创建元素：h("div", {class: "x", onclick: fn}, "文字", child...)
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (res.status === 401) {
    location.href = "/login";
    throw new Error("请先登录");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `请求失败（${res.status}）`);
  return data;
}
const jsonBody = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

let toastTimer;
function toast(text, ms = 2500) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), ms);
}

const fmtDate = (iso) => iso.slice(0, 16).replace("T", " ");
// 对话列表按内容显示图标：有截图 📷、有录音 🎙、附了资料 📚，都没有就是 💬
const convIcons = (c) => [c.has_image && "📷", c.has_audio && "🎙", c.has_material && "📚"].filter(Boolean).join("") || "💬";

// mode：chat 打字（可以语音输入、发截图、附资料）| voice 全屏语音对话（回复会读出来）
// convId 为 null 时是还没发消息的新对话：发第一条消息时才真正创建（开了不说话就不留）
// draftMaterial：新对话里选了“我来问”附上的资料，和第一条消息一起存
const state = { convId: null, mode: "chat", image: null, status: {}, sending: false, materialId: null,
  title: null, pending: false, draftMaterial: null, due: 0 };

// ---------- 页面与侧边栏 ----------

// 对话是主界面；GAP、复习、模板、资料、搜索从侧边栏打开，占满主区域
const PAGES = {
  chat: { title: null, load: () => {} },
  search: { title: "搜索对话", load: () => loadSearch() },
  gaps: { title: "我的 GAP", load: () => loadGaps() },
  review: { title: "复习", load: () => loadReview() },
  export: { title: "模板与导出", load: () => loadExportTab() },
  materials: { title: "学习资料", load: () => loadMaterials() },
};
let currentPage = "chat";

function showPage(name) {
  if (name !== "chat") leaveConversation();
  currentPage = name;
  document.querySelectorAll(".page").forEach((s) => s.classList.toggle("hidden", s.id !== `page-${name}`));
  document.querySelectorAll(".nav-item[data-page]").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
  document.body.classList.toggle("on-chat", name === "chat");
  if (name !== "chat") toggleAttachMenu(false);
  setTopbar();
  highlightConversation();
  closeDrawerOnNarrow();
  window.scrollTo(0, 0);
  PAGES[name].load();
}
// materials.js / templates.js 里还用旧名字
const showTab = (name) => showPage(name === "learn" ? "chat" : name);

// 顶栏：左边 ☰，中间是对话标题或页面名；对话里右边是“记录”和“更多”
function setTopbar() {
  const chat = currentPage === "chat";
  $("#top-title").textContent = chat ? (state.title || "MindGap") : PAGES[currentPage].title;
  const actions = [];
  if (chat && state.convId != null) {
    if (state.pending) {
      actions.push(h("button", { class: "ghost top-btn", title: "把这段对话整理进 GAP", onclick: recordCurrent }, "📌 记录"));
    }
    actions.push(h("button", { class: "ghost icon", title: "更多", onclick: conversationMenu }, "⋯"));
  }
  $("#top-actions").replaceChildren(...actions);
}

const isWide = () => matchMedia("(min-width: 900px)").matches;
function toggleDrawer() {
  if (isWide()) {
    document.body.classList.toggle("drawer-collapsed");
    try { localStorage.setItem("drawerCollapsed", document.body.classList.contains("drawer-collapsed") ? "1" : ""); } catch {}
  } else {
    document.body.classList.toggle("drawer-open");
  }
}
function closeDrawerOnNarrow() {
  if (!isWide()) document.body.classList.remove("drawer-open");
}
$("#menu-btn").addEventListener("click", toggleDrawer);
$("#drawer-close").addEventListener("click", () => (isWide() ? toggleDrawer() : document.body.classList.remove("drawer-open")));
$("#drawer-backdrop").addEventListener("click", () => document.body.classList.remove("drawer-open"));
document.querySelectorAll(".nav-item[data-page]").forEach((b) => b.addEventListener("click", () => showPage(b.dataset.page)));
$("#nav-new").addEventListener("click", newConversation);
try { if (localStorage.getItem("drawerCollapsed") === "1") document.body.classList.add("drawer-collapsed"); } catch {}

// 侧边栏的角标：今天到期几张复习
async function refreshOverview() {
  const res = await api("/api/overview").catch(() => null);
  if (!res) return;
  state.due = res.due;
  $("#due-badge").textContent = res.due;
  $("#due-badge").classList.toggle("hidden", !res.due);
  if (state.convId == null && currentPage === "chat") renderWelcomeChips();
}

// ---------- 对话记录：侧边栏列表、搜索页 ----------

const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
function dayLabel(iso) {
  const day = iso.slice(0, 10);
  const d = new Date();
  if (day === ymd(d)) return "今天";
  d.setDate(d.getDate() - 1);
  return day === ymd(d) ? "昨天" : day;
}

// 侧边栏：最近的对话按天分组；有没记录的内容时标个小点
async function loadConversations() {
  refreshPendingRecord();
  const convs = await api("/api/conversations").catch(() => null);
  if (!convs) return;
  const items = [];
  let lastDay = null;
  for (const c of convs) {
    const day = dayLabel(c.created_at);
    if (day !== lastDay) items.push(h("li", { class: "day" }, (lastDay = day)));
    items.push(h("li", { class: "conv", "data-id": c.id, onclick: () => openConversation(c.id) },
      h("span", { class: "conv-title" }, c.title),
      c.pending > 0 && h("span", { class: "dot", title: `${c.pending} 条未记录` }),
      h("button", { class: "ghost conv-more", title: "重命名、删除",
        onclick: (e) => { e.stopPropagation(); conversationMenu(c); } }, "⋯")));
  }
  if (!convs.length) items.push(h("li", { class: "drawer-empty" }, "还没有对话"));
  $("#conv-list").replaceChildren(...items);
  highlightConversation();
  if (currentPage === "search") loadSearch();
}

function highlightConversation() {
  document.querySelectorAll("#conv-list li.conv").forEach((li) =>
    li.classList.toggle("active", currentPage === "chat" && Number(li.dataset.id) === state.convId));
}

// 搜索页：搜标题和内容，可以多选删除
async function loadSearch() {
  const q = $("#conv-search").value.trim();
  const convs = await api(`/api/conversations${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  const items = [];
  let lastDay = null;
  convList.items = convs;
  for (const c of convs) {
    const day = dayLabel(c.created_at);
    if (day !== lastDay) items.push(h("li", { class: "day" }, (lastDay = day)));
    const picked = convList.selected.has(c.id);
    items.push(h("li", { class: picked ? "picked" : null, onclick: () => (convList.selecting ? togglePick(c.id) : openConversation(c.id)) },
      h("div", {}, convList.selecting && h("span", { class: "pick" }, picked ? "☑" : "☐"), `${convIcons(c)} ${c.title}`),
      h("div", { class: "sub" }, c.created_at.slice(11, 16),
        c.pending > 0 && h("span", { class: "badge" }, `${c.pending} 条未记录`))));
  }
  $("#search-list").replaceChildren(...items);
  if (!convs.length) $("#search-list").append(h("div", { class: "empty" }, q ? "没有找到相关对话。" : "还没有对话。"));
}
// ---------- 学习：选择、批量删除对话 ----------

const convList = { items: [], selecting: false, selected: new Set() };

function setSelecting(on) {
  convList.selecting = on;
  convList.selected.clear();
  $("#conv-select-bar").classList.toggle("hidden", !on);
  $("#conv-delete-bar").classList.toggle("hidden", !on);
  $("#conv-select-btn").classList.toggle("hidden", on);
  updatePickCount();
  loadSearch();
}

function togglePick(id) {
  if (convList.selected.has(id)) convList.selected.delete(id);
  else convList.selected.add(id);
  updatePickCount();
  loadSearch();
}

function updatePickCount() {
  const n = convList.selected.size;
  $("#conv-select-count").textContent = n ? `已选 ${n} 段` : "点对话来选择";
  $("#conv-delete-btn").disabled = !n;
  $("#conv-delete-btn").textContent = n ? `删除（${n} 段）` : "删除";
  $("#conv-select-all").textContent = n && n === convList.items.length ? "全不选" : "全选";
}

$("#conv-select-btn").addEventListener("click", () => setSelecting(true));
$("#conv-select-cancel").addEventListener("click", () => setSelecting(false));
$("#conv-select-all").addEventListener("click", () => {
  const all = convList.selected.size === convList.items.length;
  convList.selected = new Set(all ? [] : convList.items.map((c) => c.id));
  updatePickCount();
  loadSearch();
});

// 简单的选择对话框：返回点中的按钮的 value，点遮罩或按 Esc 返回 null
function chooseDialog(message, buttons) {
  return new Promise((resolve) => {
    const close = (value) => {
      overlay.remove();
      document.removeEventListener("keydown", onKey);
      resolve(value);
    };
    const onKey = (e) => e.key === "Escape" && close(null);
    const overlay = h("div", { class: "dialog-overlay", onclick: (e) => e.target === overlay && close(null) },
      h("div", { class: "dialog card" }, h("p", {}, message),
        h("div", { class: "dialog-actions" }, ...buttons.map((b) =>
          h("button", { class: b.class || null, onclick: () => close(b.value) }, b.label)))));
    document.addEventListener("keydown", onKey);
    document.body.append(overlay);
  });
}

// 删除选中的对话：有未记录的内容时先问要不要先记录
async function deleteConversations(ids) {
  const picked = convList.items.filter((c) => ids.includes(c.id));
  const unrecorded = picked.filter((c) => c.pending > 0);
  let choice;
  if (unrecorded.length) {
    const msgs = unrecorded.reduce((n, c) => n + c.pending, 0);
    choice = await chooseDialog(
      `删除 ${ids.length} 段对话？\n\n其中 ${unrecorded.length} 段还有未记录的内容（共 ${msgs} 条消息），直接删除的话这些内容不会进 GAP。\n截图和录音文件会一起删掉，已经记下的 GAP 保留。`,
      [{ label: "先记录再删除", value: "record", class: "primary" },
        { label: "直接删除", value: "delete", class: "btn-danger" },
        { label: "取消", value: null }]);
  } else {
    choice = await chooseDialog(`删除 ${ids.length} 段对话？\n\n截图和录音文件会一起删掉，已经记下的 GAP 保留。`,
      [{ label: "删除", value: "delete", class: "btn-danger" }, { label: "取消", value: null }]);
  }
  if (!choice) return false;
  try {
    if (choice === "record") {
      const res = await api("/api/conversations/delete", jsonBody("POST", { ids, record_first: true }));
      $("#record-all-result").replaceChildren();
      updateRecordAllButton(null, res.job);
      pollRecordAll();
      toast("正在整理，整理完自动删除");
    } else {
      const res = await api("/api/conversations/delete", jsonBody("POST", { ids }));
      toast(`已删除 ${res.deleted} 段对话`);
      if (ids.includes(state.convId)) {
        state.convId = null; // 已经删了，离开时不用再删
        newConversation();
      }
    }
  } catch (err) {
    toast(err.message, 5000);
    return false;
  }
  loadConversations();
  return true;
}

$("#conv-delete-btn").addEventListener("click", async () => {
  if (await deleteConversations([...convList.selected])) setSelecting(false);
});

let convSearchTimer;
$("#conv-search").addEventListener("input", () => {
  clearTimeout(convSearchTimer);
  convSearchTimer = setTimeout(loadSearch, 300);
});

// ---------- 对话：新对话、打开、离开 ----------

// 新对话只是一个空白的欢迎页，发第一条消息时才创建（见 ensureConversation）
function newConversation() {
  leaveConversation();
  if (currentPage !== "chat") showPage("chat");
  closeDrawerOnNarrow();
  state.title = null;
  state.pending = false;
  setLatestMaterial(null);
  $("#messages").replaceChildren();
  $("#welcome").classList.remove("hidden");
  renderWelcomeChips();
  setTopbar();
  highlightConversation();
  updateActionBtn();
  if (finePointer) $("#text-input").focus();
}

// 新对话的欢迎页：几个一点就能开始的入口
function renderWelcomeChips() {
  const chips = [
    ["📷 拍照提问", () => $("#image-input").click()],
    ["💬 陪我聊一份资料", () => showFileDialog("discuss")],
    ["🗣 语音对话练口语", () => enterVoice()],
  ];
  if (state.due) chips.push([`↻ 今天还有 ${state.due} 张待复习`, () => showPage("review")]);
  $("#welcome-chips").replaceChildren(...chips.map(([label, fn]) => h("button", { type: "button", class: "chip-btn", onclick: fn }, label)));
}

// 离开当前对话（打开别的对话、新对话、去别的页面）：一句话都没说过的对话不保留
function leaveConversation() {
  const id = state.convId;
  if (voiceOpen()) closeVoiceScreen();
  if (hf.on) hfStop();
  stopRecording(false);
  stopPlayback();
  clearTimeout(chipPoll);
  clearImage();
  $("#sel-bar").classList.add("hidden");
  if (id != null && !state.sending && !$("#messages .msg")) {
    api(`/api/conversations/${id}`, { method: "DELETE" }).catch(() => null);
  }
  state.convId = null;
  state.draftMaterial = null;
  discussWait.materialId = null;
}

// 发第一条消息（或开始语音、选“陪我聊”）时创建对话；新对话里附上的“我来问”资料一起存进去
async function ensureConversation() {
  if (state.convId != null) return state.convId;
  const body = { source: state.mode === "voice" ? "voice" : "chat" };
  if (state.draftMaterial) Object.assign(body, { material_id: state.draftMaterial.id, material_mode: "ask" });
  const conv = await api("/api/conversations", jsonBody("POST", body));
  state.convId = conv.id;
  state.draftMaterial = null;
  if (body.material_id) setLatestMaterial(body.material_id);
  state.title = conv.title;
  setTopbar();
  return conv.id;
}

async function openConversation(id) {
  if (state.convId != null && state.convId !== id) leaveConversation();
  if (currentPage !== "chat") showPage("chat");
  closeDrawerOnNarrow();
  const conv = await api(`/api/conversations/${id}`);
  state.convId = id;
  state.title = conv.title;
  if (!voiceOpen()) {
    state.mode = "chat";
    // 上次停在语音对话：打开时回到文字界面（要说话点右下角进入语音对话）
    if (conv.source === "voice") api(`/api/conversations/${id}`, jsonBody("PATCH", { source: "chat" })).catch(() => null);
  }
  state.pending = conv.messages.some((m) => m.role === "user" && !m.recorded);
  setLatestMaterial(conv.materials.at(-1)?.id ?? null);
  $("#welcome").classList.add("hidden");
  $("#messages").replaceChildren();
  const batches = new Map(conv.batches.map((b) => [b.id, b]));
  conv.messages.forEach((m, i) => {
    // 语音对话里 AI 的回复带合成好的语音，显示成“语音回复”；其他回复照常显示文字
    appendMessage(m, { spoken: m.role === "assistant" && !!m.audio_url });
    const next = conv.messages[i + 1];
    if (m.batch_id && next?.batch_id !== m.batch_id && batches.has(m.batch_id)) {
      $("#messages").append(renderRecordCard(batches.get(m.batch_id)));
    }
  });
  setTopbar();
  highlightConversation();
  updateActionBtn();
  watchMaterialChips();
  scrollToBottom();
}

function setLatestMaterial(id) {
  state.materialId = id;
}

// 顶栏的“⋯”：查看资料、重命名、删除。侧边栏里每段对话的“⋯”也用它（传入那段对话）
async function conversationMenu(c = null) {
  const id = c?.id ?? state.convId;
  const current = id === state.convId;
  const title = c?.title ?? state.title;
  const choice = await chooseDialog(`「${title}」`, [
    current && state.materialId && { label: "❐ 查看附上的资料", value: "material" },
    { label: "✎ 重命名", value: "rename" },
    { label: "删除对话", value: "delete", class: "btn-danger" },
    { label: "取消", value: null },
  ].filter(Boolean));
  if (choice === "material") return openMaterial(state.materialId);
  if (choice === "rename") {
    const name = prompt("给这段对话起个名字", title)?.trim();
    if (!name) return;
    try {
      await api(`/api/conversations/${id}`, jsonBody("PATCH", { title: name }));
    } catch (err) {
      return toast(err.message, 4000);
    }
    if (current) {
      state.title = name;
      setTopbar();
    }
    loadConversations();
  } else if (choice === "delete") {
    const convs = await api("/api/conversations").catch(() => []);
    convList.items = convs.some((x) => x.id === id) ? convs : [...convs, { id, pending: 0 }];
    await deleteConversations([id]);
  }
}

// 只记录当前这段对话
async function recordCurrent() {
  const id = state.convId;
  toast("正在整理这段对话…", 60000);
  try {
    const res = await api(`/api/conversations/${id}/record`, { method: "POST" });
    toast(res.gaps.length ? `记下了 ${res.gaps.length} 项` : "这次没有提炼出 GAP", 3000);
  } catch (err) {
    return toast(err.message, 5000);
  }
  if (state.convId === id) await openConversation(id);
  loadConversations();
  refreshOverview();
}

// ---------- 对话：附上的资料 ----------

const WAITING = ["transcribing", "preparing"];
const discussWait = { convId: null, materialId: null }; // 选了“陪我聊”、等资料识别完再让 AI 开口

function buildMaterialChip(m) {
  const mat = m.material || { title: m.text, status: "deleted" };
  const status = mat.status === "deleted" ? "已删除" : mat.status !== "ready" ? describeMaterialStatus(mat) : null;
  return h("div", {
    class: "msg-event", "data-msg-id": m.id, "data-mat": mat.id ?? "", "data-mode": mat.mode || "ask",
    "data-wait": WAITING.includes(mat.status) ? "1" : null,
  }, h("button", { class: "chip", disabled: mat.id ? null : "", onclick: () => mat.id && openMaterial(mat.id) },
    `📚 附上了资料《${mat.title}》${mat.mode === "discuss" ? " · 陪我聊" : ""}`,
    status && h("span", { class: `badge ${mat.status === "failed" || mat.status === "deleted" ? "" : "badge-wait"}` }, status)));
}

// 还在转写、备课的资料：隔几秒刷新一下状态，好了提示一句
let chipPoll;
function watchMaterialChips() {
  clearTimeout(chipPoll);
  if (state.convId == null || !document.querySelector("#messages .msg-event[data-wait]")) return;
  const convId = state.convId;
  chipPoll = setTimeout(async () => {
    const list = await api("/api/materials").catch(() => null);
    if (state.convId !== convId) return;
    for (const el of document.querySelectorAll("#messages .msg-event[data-wait]")) {
      const m = list?.find((x) => x.id === Number(el.dataset.mat));
      if (!m) continue;
      const opening = discussWait.materialId === m.id && discussWait.convId === convId && m.status !== "transcribing";
      if (m.status === "ready" && !opening) toast(`《${m.title}》准备好了，可以问了`);
      else if (m.status === "failed") toast(`《${m.title}》处理出错了，去资料页重试`, 4000);
      el.replaceWith(buildMaterialChip({ id: Number(el.dataset.msgId), role: "material",
        material: { id: m.id, title: m.title, status: m.status, progress: m.progress, mode: el.dataset.mode } }));
      if (opening) {
        discussWait.materialId = null;
        if (m.status !== "failed") startDiscussion();
      }
    }
    watchMaterialChips();
  }, 2500);
}

// 输入框左边的 ＋：图片（跟这条消息一起发）或文件（附上一份资料）
function toggleAttachMenu(show = $("#attach-menu").classList.contains("hidden")) {
  $("#attach-menu").classList.toggle("hidden", !show);
}
$("#attach-btn").addEventListener("click", () => toggleAttachMenu());
document.addEventListener("click", (e) => {
  if (!$("#attach-menu").classList.contains("hidden") && !e.target.closest("#composer")) toggleAttachMenu(false);
});
$("#attach-menu").addEventListener("click", (e) => {
  const act = e.target.closest("button[data-attach]")?.dataset.attach;
  toggleAttachMenu(false);
  if (act === "image") $("#image-input").click();
  else if (act === "file") showFileDialog();
});

// 选一份资料：资料库里的，或上传新的。mode 指定了用法就不再问
async function showFileDialog(mode = null) {
  unlockAudio();
  let list;
  try {
    list = (await api("/api/materials")).filter((m) => m.status !== "failed");
  } catch (err) {
    return toast(err.message, 4000);
  }
  const picked = await materialDialog(list);
  if (picked) await attachMaterial(picked.id, picked.title, mode);
}

// 附资料时选怎么用：陪我聊（AI 先开口，围绕资料展开对话）或我来问（看的时候遇到问题来问）
function chooseMaterialMode(title) {
  return chooseDialog(`怎么用《${title}》？\n\n💬 陪我聊：AI 读过它，先开个头，围绕它用英语和你聊。\n❓ 我来问：看的时候遇到问题，描述一下在哪儿来问。`,
    [{ label: "💬 陪我聊", value: "discuss", class: "primary" }, { label: "❓ 我来问", value: "ask" }, { label: "取消", value: null }]);
}

async function attachMaterial(id, title, mode = null) {
  toggleAttachMenu(false);
  mode = mode || (await chooseMaterialMode(title));
  if (!mode) return;
  unlockAudio(); // 陪我聊时 AI 马上开口，趁这次点击先解锁声音
  await useMaterial(id, title, mode);
}

// 把资料用进对话。新对话里：“我来问”先挂在页面上、和第一条消息一起存；“陪我聊”马上创建对话让 AI 开口
async function useMaterial(id, title, mode) {
  if (state.convId == null && mode === "ask") {
    const m = await api(`/api/materials/${id}`).catch(() => ({ id, title, status: "ready" }));
    state.draftMaterial = { id, title };
    setLatestMaterial(id);
    $("#welcome").classList.add("hidden");
    $("#messages").replaceChildren(buildMaterialChip({ id: "draft", role: "material",
      material: { id, title: m.title, status: m.status, progress: m.progress, mode: "ask" } }));
    return toast(`已附上《${m.title}》，直接描述想问的地方就行`, 3500);
  }
  let msg;
  try {
    if (state.convId == null) {
      const conv = await api("/api/conversations", jsonBody("POST", {
        source: state.mode === "voice" ? "voice" : "chat", material_id: id, material_mode: mode }));
      await openConversation(conv.id);
      return startDiscussionWhenReady(id);
    }
    msg = await api(`/api/conversations/${state.convId}/materials`, jsonBody("POST", { material_id: id, mode }));
  } catch (err) {
    return toast(err.message, 4000);
  }
  if (!document.querySelector(`#messages [data-msg-id="${msg.id}"]`)) {
    $("#messages").append(buildMaterialChip(msg));
    scrollToBottom();
  }
  setLatestMaterial(msg.material.id);
  watchMaterialChips();
  if (mode === "discuss") return startDiscussionWhenReady(msg.material.id, msg.material.status);
  toast(WAITING.includes(msg.material.status)
    ? `已附上《${msg.material.title}》，正在准备，可以先接着聊`
    : `已附上《${msg.material.title}》，直接描述想问的地方就行`, 3500);
}

// 在对话里直接上传资料文件：标题先用文件名，之后可以在资料页改
const MEDIA_EXT = /\.(mp3|m4a|wav|aac|ogg|opus|flac|mp4|mov|webm|mkv)$/i;
$("#mat-file-input").addEventListener("change", async (e) => {
  const files = [...e.target.files];
  const file = files[0];
  e.target.value = "";
  if (!file) return;
  const form = new FormData();
  const title = file.name.replace(/\.[^.]+$/, "");
  form.append("title", title);
  try {
    let res;
    if (files.every((f) => f.type.startsWith("image/"))) {
      toast("上传中…", 120000); // 一次选的几张图合成一份资料
      await appendImages(form, files);
      res = await api("/api/materials/images", { method: "POST", body: form });
    } else if (/^(audio|video)\//.test(file.type) || MEDIA_EXT.test(file.name)) {
      toast("正在读取声音…", 120000);
      const chunks = await mediaToChunks(file);
      chunks.forEach((c, i) => form.append("chunks", c, `${i}.wav`));
      toast("上传中…", 120000);
      res = await api("/api/materials/audio", { method: "POST", body: form });
    } else {
      form.append("file", file);
      toast("上传中…", 120000);
      res = await api("/api/materials", { method: "POST", body: form });
    }
    toast("上传好了", 1500);
    await attachMaterial(res.id, res.title);
  } catch (err) {
    toast(err.message, 5000);
  }
});

function buildMessage(m, { spoken = false } = {}) {
  if (m.role === "material") return buildMaterialChip(m);
  const el = h("div", { class: `msg ${m.role}${m.recorded ? " recorded" : ""}` },
    m.image_url && h("img", { src: m.image_url, alt: "截图" }),
    m.audio_url && !spoken && h("audio", { src: m.audio_url, controls: "", preload: "none" }));
  if (spoken) {
    renderSpokenReply(m, el);
  } else if (m.role === "assistant") {
    el.append(h("div", { class: "md" }, ...renderMarkdown(m.text)));
    if (!m.audio_url) {
      el.append(h("div", {}, h("button", { class: "speak-btn", onclick: (e) => readAloud(m.text, e.currentTarget) }, "🔊 朗读")));
    }
  } else if (m.text) {
    el.append(h("span", { class: "user-text" }, ...renderCorrected(m.text, m.correction)));
  }
  return el;
}

// ---------- 对话：标在用户原句上的改正 ----------

// 错误：红线划掉、补上正确的；不地道：蓝色波浪线，后面给出地道说法。点一下就追问为什么
function renderCorrected(text, correction) {
  const edits = correction?.edits || [];
  if (!edits.length) return [text];
  const out = [];
  let pos = 0;
  for (const e of edits) {
    if (e.start < pos) continue;
    out.push(text.slice(pos, e.start), renderFix(e));
    pos = e.end;
  }
  out.push(text.slice(pos));
  return out.filter((x) => x !== "");
}

function renderFix(e) {
  const ask = (ev) => {
    ev.stopPropagation();
    askAboutFix(e);
  };
  if (e.type === "style") {
    return h("span", { class: "fix fix-style", title: "更地道的说法，点一下问为什么", onclick: ask },
      h("span", { class: "fix-orig" }, e.original), h("span", { class: "fix-note" }, ` → ${e.replacement}`));
  }
  const parts = [];
  wordDiff(e.original, e.replacement).forEach(([op, word], i) => {
    if (i) parts.push(" ");
    parts.push(op === "del" ? h("del", {}, word) : op === "ins" ? h("ins", {}, word) : word);
  });
  return h("span", { class: "fix fix-error", title: "点一下问为什么", onclick: ask }, ...parts);
}

// 逐词比对：a apple → an apple 得到 [删 a][加 an][apple]
function wordDiff(a, b) {
  const x = a.split(/\s+/).filter(Boolean), y = b.split(/\s+/).filter(Boolean);
  const L = Array.from({ length: x.length + 1 }, () => new Array(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) {
    for (let j = y.length - 1; j >= 0; j--) {
      L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
    }
  }
  const out = [];
  let i = 0, j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { out.push(["eq", x[i]]); i++; j++; }
    else if (i < x.length && (j === y.length || L[i + 1][j] >= L[i][j + 1])) { out.push(["del", x[i]]); i++; }
    else { out.push(["ins", y[j]]); j++; }
  }
  return out;
}

function askAboutFix(e) {
  if (state.sending) return toast("等 AI 回答完再问");
  sendText(e.type === "style"
    ? `为什么说“${e.replacement}”比“${e.original}”更地道？`
    : `为什么“${e.original}”要改成“${e.replacement}”？`, null, null, { check: false });
}

function appendMessage(m, { autoplay = false, spoken = false } = {}) {
  const el = buildMessage(m, { spoken });
  $("#messages").append(el);
  if (autoplay && m.role === "assistant") {
    if (m.audio_url) playAudio(m.audio_url);
    else speak(stripMarkdown(m.text));
  }
  return el;
}
const scrollToBottom = () => window.scrollTo(0, document.body.scrollHeight);

// ---------- 截图 / 文字输入 ----------

// 截图在上传前缩小到最长边 2000px，减少流量和模型费用
async function shrinkImage(file, maxSide = 2000) {
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap || Math.max(bitmap.width, bitmap.height) <= maxSide) return file;
  const scale = maxSide / Math.max(bitmap.width, bitmap.height);
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  const blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.9));
  return new File([blob], "screenshot.jpg", { type: "image/jpeg" });
}

async function setImage(file) {
  state.image = await shrinkImage(file);
  $("#image-preview img").src = URL.createObjectURL(state.image);
  $("#image-preview").classList.remove("hidden");
  $("#welcome").classList.add("hidden");
  updateActionBtn();
  $("#text-input").focus();
}
$("#image-input").addEventListener("change", (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (file) setImage(file);
});
// 电脑上可以直接 Ctrl+V 粘贴截图
$("#text-input").addEventListener("paste", (e) => {
  const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
  if (!file) return;
  e.preventDefault();
  setImage(file);
});
function clearImage() {
  state.image = null;
  $("#image-preview").classList.add("hidden");
  updateActionBtn();
}
$("#image-clear").addEventListener("click", clearImage);

$("#text-input").addEventListener("input", (e) => {
  e.target.style.height = "auto";
  e.target.style.height = e.target.scrollHeight + "px";
  updateActionBtn();
});

// 电脑上回车发送、Shift+回车换行；手机上回车照常换行。输入法选字时的回车不算
const finePointer = matchMedia("(pointer: fine)").matches;
$("#text-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229 && finePointer) {
    e.preventDefault();
    $("#composer").requestSubmit();
  }
});

// 发送输入框里的内容：文字、截图、语音输入可以一起发
function submitComposer(audio = null) {
  const text = $("#text-input").value.trim();
  if (!text && !state.image && !audio) return;
  const image = state.image;
  $("#text-input").value = "";
  $("#text-input").style.height = "auto";
  clearImage();
  toggleAttachMenu(false);
  sendText(text, image, audio);
}

$("#composer").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (state.sending) return;
  if (recorder.btn === $("#composer-mic")) { // 正在语音输入时点发送：说完了，连同文字一起发
    const wav = await toggleRecording($("#composer-mic"), "🎙", "", true);
    return wav && submitComposer(wav);
  }
  submitComposer();
});

// 最右边的按钮：输入框空着时是“进入语音对话”，有文字、图片或正在语音输入时变成“发送”
const composerHasContent = () => !!($("#text-input").value.trim() || state.image || recorder.btn === $("#composer-mic"));
function updateActionBtn() {
  const btn = $("#action-btn");
  const send = composerHasContent();
  btn.disabled = state.sending;
  btn.classList.toggle("send", send || state.sending);
  btn.textContent = state.sending ? "…" : send ? "↑" : "◉";
  btn.title = state.sending ? "AI 正在回答" : send ? "发送" : "语音对话";
}
$("#action-btn").addEventListener("click", () => {
  if (state.sending) return;
  if (composerHasContent()) $("#composer").requestSubmit();
  else enterVoice();
});

// 语音输入：点一下开始说，再点一下发送。AI 听原声回答，照常用文字回复
$("#composer-mic").addEventListener("click", async () => {
  if (state.sending && !recorder.ctx) return toast("等 AI 回答完再说");
  const wav = await toggleRecording($("#composer-mic"), "🎙", "", true);
  if (wav) submitComposer(wav);
});

// ---------- 语音：录音（16kHz 单声道 WAV） ----------

const recorder = { stream: null, ctx: null, node: null, chunks: [], startedAt: 0, timer: null };

async function startRecording(onFrame = null) {
  if (!navigator.mediaDevices?.getUserMedia) {
    toast("当前页面不能使用麦克风：请通过 https 网址（tunnel.bat 生成的地址）或本机 127.0.0.1 打开。", 6000);
    return false;
  }
  try {
    recorder.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch {
    toast("没有拿到麦克风权限，请在浏览器设置里允许。", 5000);
    return false;
  }
  recorder.ctx = new (window.AudioContext || window.webkitAudioContext)();
  const source = recorder.ctx.createMediaStreamSource(recorder.stream);
  recorder.node = recorder.ctx.createScriptProcessor(4096, 1, 1);
  recorder.chunks = [];
  recorder.onFrame = onFrame;
  recorder.node.onaudioprocess = (e) => {
    const data = new Float32Array(e.inputBuffer.getChannelData(0));
    if (recorder.onFrame) recorder.onFrame(data);
    else recorder.chunks.push(data);
  };
  source.connect(recorder.node);
  recorder.node.connect(recorder.ctx.destination);
  recorder.startedAt = Date.now();
  return true;
}

// 停止录音；keep=true 时返回 WAV Blob
function stopRecording(keep = true) {
  if (!recorder.ctx) return null;
  recorder.node.disconnect();
  recorder.stream.getTracks().forEach((t) => t.stop());
  const rate = recorder.ctx.sampleRate;
  recorder.ctx.close();
  recorder.ctx = null;
  clearInterval(recorder.timer);
  if (recorder.btn) {
    recorder.btn.classList.remove("recording");
    recorder.btn.textContent = recorder.idleLabel;
    recorder.btn = null;
    updateActionBtn();
  }
  if (!keep) return null;
  const length = recorder.chunks.reduce((n, c) => n + c.length, 0);
  const samples = new Float32Array(length);
  let offset = 0;
  for (const c of recorder.chunks) { samples.set(c, offset); offset += c.length; }
  const out = downsample(samples, rate, 16000);
  recorder.level = speechLevel(out, 16000);
  return encodeWav(out, 16000);
}

// 录音里有没有人说话：没说话时有的麦克风（带降噪、静音门）送来的是纯 0，模型听到静音会编出一句话来。
// 和服务端 voice.has_speech 用同样的标准：30ms 一帧，音量超过 150/32768 的帧加起来不到 0.2 秒就算没说话
const SPEECH_LEVEL = 150 / 32768;
function speechLevel(samples, rate) {
  const step = Math.round(rate * 0.03);
  let loud = 0;
  let peak = 0;
  for (let i = 0; i + step <= samples.length; i += step) {
    let sum = 0;
    for (let j = i; j < i + step; j++) {
      sum += samples[j] * samples[j];
      peak = Math.max(peak, Math.abs(samples[j]));
    }
    if (sum / step >= SPEECH_LEVEL * SPEECH_LEVEL) loud++;
  }
  return { speech: loud * 0.03, peak };
}

const isNoSpeech = (err) => /没听到你说话/.test(err?.message || "");

function downsample(samples, fromRate, toRate) {
  if (fromRate === toRate) return samples;
  const ratio = fromRate / toRate;
  const out = new Float32Array(Math.floor(samples.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio), end = Math.min(Math.floor((i + 1) * ratio), samples.length);
    let sum = 0;
    for (let j = start; j < end; j++) sum += samples[j];
    out[i] = sum / Math.max(end - start, 1);
  }
  return out;
}

function encodeWav(samples, rate) {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const str = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); str(8, "WAVE");
  str(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  str(36, "data"); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

// ---------- 语音：播放 ----------

// 手机浏览器只允许在用户点击时开始播放声音：第一次点击时先“解锁”播放器和朗读
const player = new Audio();
let audioUnlocked = false;
function unlockAudio() {
  pcmContext();
  if (audioUnlocked) return;
  audioUnlocked = true;
  player.src = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
  player.play().catch(() => {});
  if ("speechSynthesis" in window) speechSynthesis.speak(new SpeechSynthesisUtterance(""));
}
function playAudio(url) {
  player.src = url;
  player.play().catch(() => toast("点消息里的播放按钮收听回复"));
}
function speak(text) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = /[一-鿿]/.test(text) ? "zh-CN" : "en-US";
  speechSynthesis.speak(u);
}

// 一个按钮控制录音：第一次点开始，再点结束并返回 WAV；正在开始录音或录得太短时返回 null
// compact：小按钮只显示秒数
async function toggleRecording(btn, idleLabel, stopHint, compact = false) {
  unlockAudio();
  if (!recorder.ctx) {
    player.pause();
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (!(await startRecording())) return null;
    recorder.btn = btn;
    recorder.idleLabel = idleLabel;
    updateActionBtn(); // 语音输入时最右边的按钮变成“发送”
    btn.classList.add("recording");
    const tick = () => {
      const s = Math.round((Date.now() - recorder.startedAt) / 1000);
      btn.textContent = compact ? `● ${s}s` : `● 录音中 ${s}s · ${stopHint}`;
    };
    tick();
    recorder.timer = setInterval(tick, 500);
    return null;
  }
  const seconds = (Date.now() - recorder.startedAt) / 1000;
  const wav = stopRecording(true);
  if (seconds < 0.8) {
    toast("说得太短了，再试一次");
    return null;
  }
  if (recorder.level.peak === 0) {
    toast("麦克风传来的是完全静音：检查一下麦克风有没有被静音、被别的程序占用，或者换个麦克风试试", 6000);
    return null;
  }
  if (recorder.level.speech < 0.2) {
    toast("没听到你说话，再说一次试试（离麦克风近一点）", 4000);
    return null;
  }
  return wav;
}

// ---------- 语音对话：逐句播放 ----------

// AI 的回复一句一句到达，按顺序排队播放；用户开口或点麦克风时整队清空。
// 服务端合成时收到的是一小段一小段的原始音频（PCM），用 Web Audio 无缝接着播；设备朗读时按句排队
const speech = { queue: [], playing: false, turn: 0, muted: 0, idleWaiters: [] };
const pcm = { ctx: null, next: 0, sources: new Set(), streaming: false };

function pcmContext() {
  if (!pcm.ctx) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    pcm.ctx = new Ctx();
  }
  if (pcm.ctx.state === "suspended") pcm.ctx.resume().catch(() => {});
  return pcm.ctx;
}

function playPcm(b64, rate, turn) {
  if (turn <= speech.muted) return;
  const ctx = pcmContext();
  if (!ctx) return;
  const bin = atob(b64);
  const n = bin.length >> 1;
  if (!n) return;
  const buffer = ctx.createBuffer(1, n, rate);
  const ch = buffer.getChannelData(0);
  for (let i = 0; i < n; i++) {
    let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8);
    if (v >= 0x8000) v -= 0x10000;
    ch[i] = v / 0x8000;
  }
  const src = ctx.createBufferSource();
  src.buffer = buffer;
  src.connect(ctx.destination);
  const at = Math.max(ctx.currentTime + 0.05, pcm.next);
  src.start(at);
  pcm.next = at + buffer.duration;
  pcm.sources.add(src);
  src.onended = () => {
    pcm.sources.delete(src);
    checkIdle();
  };
  hfSetState("speaking");
}

const isIdle = () => !speech.playing && !speech.queue.length && !pcm.sources.size && !pcm.streaming;
function checkIdle() {
  if (isIdle()) speech.idleWaiters.splice(0).forEach((resolve) => resolve());
}

function speakNow(text, rate, onend) {
  if (!("speechSynthesis" in window)) return onend?.();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = /[一-鿿]/.test(text) ? "zh-CN" : "en-US";
  u.rate = rate;
  // 有些浏览器读完不触发 onend：按文字长度估一个时间兜底，免得队列卡住
  let finished = false;
  const finish = () => { if (!finished) { finished = true; clearTimeout(timer); onend?.(); } };
  const timer = setTimeout(finish, 2000 + (text.length * 90) / rate);
  u.onend = u.onerror = finish;
  speechSynthesis.speak(u);
}

function enqueueSpeech(item, turn) {
  if (turn <= speech.muted) return; // 这一轮已被打断，后面到的句子不再播放
  speech.queue.push(item);
  pumpSpeech();
}

function pumpSpeech() {
  if (speech.playing) return;
  const item = speech.queue.shift();
  if (!item) return checkIdle();
  speech.playing = true;
  hfSetState("speaking");
  const next = () => {
    if (!speech.playing) return;
    speech.playing = false;
    pumpSpeech();
  };
  if (item.url) {
    player.src = item.url;
    player.defaultPlaybackRate = player.playbackRate = 1;
    player.onended = player.onerror = next;
    player.play().catch(next);
  } else {
    speakNow(item.text, 1, next);
  }
}

function stopPlayback() {
  speech.muted = speech.turn;
  speech.queue = [];
  speech.playing = false;
  player.onended = player.onerror = null;
  player.pause();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  for (const src of pcm.sources) {
    src.onended = null;
    try { src.stop(); } catch {}
  }
  pcm.sources.clear();
  pcm.next = 0;
  pcm.streaming = false;
  speech.idleWaiters.splice(0).forEach((resolve) => resolve());
}

// 等这一轮的语音全部播完（或被打断）
const playbackIdle = () => new Promise((resolve) => (isIdle() ? resolve() : speech.idleWaiters.push(resolve)));

// 重播一条 AI 语音回复；rate < 1 为慢速
function replayMessage(m, rate = 1) {
  unlockAudio();
  stopPlayback();
  if (m.audio_url) {
    player.src = m.audio_url;
    player.defaultPlaybackRate = player.playbackRate = rate;
    player.play().catch(() => {});
  } else {
    speakNow(stripMarkdown(m.text), rate);
  }
}

// ---------- 语音对话：发送一轮 ----------

// “隐藏 AI 文字”只在语音对话里生效；回到打字后语音回复也显示文字
const textHidden = () => state.mode === "voice" && $("#hide-text-toggle").checked;

function renderVoicePending(reply) {
  if (!reply) return [h("span", { class: "muted" }, "AI 正在听你说…")];
  if (textHidden()) return [h("span", { class: "muted" }, "🔊 AI 正在回答…")];
  return [h("div", { class: "md" }, ...renderMarkdown(reply))];
}

async function sendVoice(wav) {
  const turn = ++speech.turn;
  const first = !$("#messages .msg");
  setVoiceBusy(true);
  hfSetState("waiting");
  let convId;
  try {
    convId = await ensureConversation(); // 新对话：第一次开口时才创建
  } catch (err) {
    setVoiceBusy(false);
    return toast(err.message, 5000);
  }
  $("#welcome").classList.add("hidden");
  const userEl = appendMessage({ role: "user", text: "", audio_url: URL.createObjectURL(wav) });
  const heard = h("div", { class: "muted" }, "识别中…");
  userEl.append(heard);
  const aiEl = h("div", { class: "msg assistant" }, ...renderVoicePending(""));
  $("#messages").append(aiEl);
  scrollToBottom();
  caption("you", h("span", { class: "muted" }, "识别中…"));
  captionAi("");
  pcm.streaming = state.status.tts === "server";

  const form = new FormData();
  form.append("audio", wav, "speech.wav");
  let reply = "";
  let failed = false;
  try {
    const res = await fetch(`/api/conversations/${convId}/voice/stream`, { method: "POST", body: form });
    if (res.status === 401) return (location.href = "/login");
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `请求失败（${res.status}）`);
    }
    await readEvents(res, (ev) => {
      if (ev.type === "transcript") {
        heard.textContent = ev.text;
        heard.className = "";
        caption("you", ev.text);
      } else if (ev.type === "correction") {
        heard.replaceChildren(...renderCorrected(ev.text, ev.correction));
        caption("you", ...renderCorrected(ev.text, ev.correction));
      } else if (ev.type === "sentence") {
        reply += (reply && !/[一-鿿]$/.test(reply) ? " " : "") + ev.text;
        aiEl.replaceChildren(...renderVoicePending(reply));
        captionAi(reply);
        if (state.status.tts !== "server") enqueueSpeech({ text: stripMarkdown(ev.text) }, turn);
        if (nearBottom()) scrollToBottom();
      } else if (ev.type === "pcm") {
        playPcm(ev.data, ev.rate, turn);
      } else if (ev.type === "audio_fail") {
        toast("有一句语音没合成出来，可以点“显示文字”看", 4000);
      } else if (ev.type === "done") {
        userEl.replaceWith(buildMessage(ev.user));
        aiEl.replaceWith(buildMessage(ev.assistant, { spoken: true }));
        state.pending = true;
        setTopbar();
      } else if (ev.type === "error") {
        throw new Error(ev.detail);
      }
    });
    if (first) {
      refreshTitleLater(convId);
      loadConversations();
    }
  } catch (err) {
    failed = true;
    aiEl.remove();
    caption("you");
    if (!reply && isNoSpeech(err)) userEl.remove(); // 没人说话：这条语音不留，重说就行
    else if (!reply) markVoiceFailed(userEl, heard, wav);
    toast(err instanceof TypeError ? "网络连接失败，请检查网络后重试" : err.message, 5000);
  } finally {
    setVoiceBusy(false);
    if (turn === speech.turn) {
      pcm.streaming = false;
      checkIdle();
    }
  }
  if (!failed) await playbackIdle();
  // 用户已经在说下一句（插话）时不要打断录音
  if (hf.on && turn === speech.turn && (hf.state === "waiting" || hf.state === "speaking")) hfListen();
}

// ---------- 陪我聊：AI 先开口 ----------

// 资料有文字了就让 AI 开口；音频、图片还在识别的，等识别完（watchMaterialChips 里）再开口
async function startDiscussionWhenReady(materialId, status) {
  if (status === undefined) status = (await api(`/api/materials/${materialId}`).catch(() => null))?.status;
  if (status === "transcribing") {
    Object.assign(discussWait, { convId: state.convId, materialId });
    toast("资料还在识别，识别完 AI 会先开口", 4000);
    watchMaterialChips();
    return;
  }
  await startDiscussion();
}

// 语音对话里逐句播出来（和语音回复一样）；打字时逐段显示
async function startDiscussion() {
  const convId = state.convId;
  const voiceMode = state.mode === "voice";
  const turn = ++speech.turn;
  $("#welcome").classList.add("hidden");
  if (voiceMode) captionAi("");
  const aiEl = h("div", { class: "msg assistant" },
    ...(voiceMode ? renderVoicePending("") : [h("span", { class: "muted" }, "AI 在读资料，想想从哪儿聊起…")]));
  $("#messages").append(aiEl);
  scrollToBottom();
  if (voiceMode) {
    setVoiceBusy(true);
    pcm.streaming = state.status.tts === "server";
  }
  let reply = "";
  let failed = false;
  try {
    const res = await fetch(`/api/conversations/${convId}/opener`, { method: "POST" });
    if (res.status === 401) return (location.href = "/login");
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `请求失败（${res.status}）`);
    }
    await readEvents(res, (ev) => {
      if (ev.type === "delta") {
        reply += ev.text;
        aiEl.replaceChildren(h("div", { class: "md" }, ...renderMarkdown(reply)));
        if (nearBottom()) scrollToBottom();
      } else if (ev.type === "sentence") {
        reply += (reply && !/[一-鿿]$/.test(reply) ? " " : "") + ev.text;
        aiEl.replaceChildren(...renderVoicePending(reply));
        captionAi(reply);
        if (state.status.tts !== "server") enqueueSpeech({ text: stripMarkdown(ev.text) }, turn);
        if (nearBottom()) scrollToBottom();
      } else if (ev.type === "pcm") {
        playPcm(ev.data, ev.rate, turn);
      } else if (ev.type === "audio_fail") {
        toast("有一句语音没合成出来，可以点“显示文字”看", 4000);
      } else if (ev.type === "done") {
        aiEl.replaceWith(buildMessage(ev.assistant, { spoken: voiceMode }));
        loadConversations(); // AI 开了口，这段对话就算数了
      } else if (ev.type === "error") {
        throw new Error(ev.detail);
      }
    });
  } catch (err) {
    failed = true;
    aiEl.remove();
    toast(`AI 没能开口：${err instanceof TypeError ? "网络连接失败" : err.message}。可以直接先说一句`, 5000);
  } finally {
    if (voiceMode) {
      setVoiceBusy(false);
      if (turn === speech.turn) {
        pcm.streaming = false;
        checkIdle();
      }
    }
  }
  if (voiceMode && !failed) {
    await playbackIdle();
    if (hf.on && turn === speech.turn && (hf.state === "waiting" || hf.state === "speaking")) hfListen();
  }
}

// 语音对话里附资料：从资料库选一份，或上传新的
function materialDialog(list) {
  return new Promise((resolve) => {
    const close = (value) => {
      overlay.remove();
      document.removeEventListener("keydown", onKey);
      resolve(value);
    };
    const onKey = (e) => e.key === "Escape" && close(null);
    const overlay = h("div", { class: "dialog-overlay", onclick: (e) => e.target === overlay && close(null) },
      h("div", { class: "dialog card" }, h("p", {}, "附上一份资料，围绕它聊"),
        list.length
          ? h("div", { class: "mat-list-dialog" }, ...list.map((m) => h("button", { onclick: () => close(m) }, `📚 ${m.title}`,
            m.status !== "ready" ? h("span", { class: "badge badge-wait" }, describeMaterialStatus(m)) : null)))
          : h("p", { class: "muted" }, "资料库还是空的，上传一份吧：文章、小说、报纸照片、课程录音都行。"),
        h("div", { class: "dialog-actions" },
          // 选文件要在点击里直接触发，手机浏览器才允许
          h("button", { class: "primary", onclick: () => { $("#mat-file-input").click(); close(null); } }, "📤 上传新资料"),
          h("button", { onclick: () => close(null) }, "取消"))));
    document.addEventListener("keydown", onKey);
    document.body.append(overlay);
  });
}

$("#voice-mat-btn").addEventListener("click", () => showFileDialog());

function markVoiceFailed(userEl, heard, wav) {
  userEl.classList.add("failed");
  heard.remove();
  userEl.append(h("button", {
    class: "retry-btn",
    onclick: () => { userEl.remove(); sendVoice(wav); },
  }, "发送失败，点这里重试"));
}

function setVoiceBusy(on) {
  state.sending = on;
  $("#mic-btn").disabled = on && !hf.on; // 免按键时 AI 想的时候也能点麦克风结束
  updateActionBtn();
  voiceVisual();
}

// 按键模式：点一下开始录，再点一下发送；AI 说话时点一下会打断它
$("#mic-btn").addEventListener("click", async () => {
  const btn = $("#mic-btn");
  if (btn.disabled) return;
  if ($("#hf-toggle").checked) return hf.on ? hfStop() : hfStart();
  stopPlayback();
  const wav = await toggleRecording(btn, "🎙", "", true);
  voiceVisual();
  if (wav) sendVoice(wav);
});

// ---------- 语音对话：全屏界面 ----------

// 进入语音对话是同一段对话换个界面：说的话照样记在对话里，退出后都在。新对话里第一次开口时才创建
const voiceOpen = () => !$("#voice-screen").classList.contains("hidden");
let voiceTimer;

async function enterVoice() {
  unlockAudio();
  if (state.sending) return toast("等 AI 回答完再进入语音对话");
  toggleAttachMenu(false);
  if (recorder.btn === $("#composer-mic")) stopRecording(false);
  stopPlayback();
  state.mode = "voice";
  if (state.convId != null) api(`/api/conversations/${state.convId}`, jsonBody("PATCH", { source: "voice" })).catch(() => null);
  $("#vs-you").replaceChildren();
  $("#vs-ai").replaceChildren();
  $("#vs-mode-menu").classList.add("hidden");
  $("#voice-screen").classList.remove("hidden");
  document.body.classList.add("voice-on");
  clearInterval(voiceTimer);
  voiceTimer = setInterval(voiceVisual, 150);
  voiceVisual();
}

// 只收起全屏界面（离开对话时用）；exitVoice 还会切回文字、刷新对话
function closeVoiceScreen() {
  if (hf.on) hfStop();
  if (recorder.btn === $("#mic-btn")) stopRecording(false);
  stopPlayback();
  clearInterval(voiceTimer);
  $("#voice-screen").classList.add("hidden");
  document.body.classList.remove("voice-on");
  state.mode = "chat";
}

async function exitVoice() {
  closeVoiceScreen();
  if (state.convId == null) return;
  api(`/api/conversations/${state.convId}`, jsonBody("PATCH", { source: "chat" })).catch(() => null);
  await openConversation(state.convId); // 语音回复在文字界面里照常显示文字
  loadConversations();
}
$("#vs-end").addEventListener("click", exitVoice);

// 中间的圆和下面一行字：在听、在想、在说
function voiceVisual() {
  if (!voiceOpen()) return;
  const mic = $("#mic-btn");
  const recording = recorder.btn === mic || (hf.on && hf.state === "capturing");
  let st, text;
  if (recording) [st, text] = ["listening", hf.on ? "你在说…" : "在听… 说完点一下麦克风发送"];
  else if (state.sending) [st, text] = ["thinking", "AI 在想…"];
  else if (!isIdle()) [st, text] = ["speaking", hf.on ? "AI 在说 · 直接开口可以打断" : "AI 在说 · 点麦克风可以打断"];
  else if (hf.on) [st, text] = ["ready", "在听，直接说就行"];
  else [st, text] = ["idle", $("#hf-toggle").checked ? "点麦克风，开始免按键对话" : "点一下麦克风开始说话"];
  $("#vs-orb").className = `orb ${st}`;
  $("#voice-status").textContent = text;
  if (recorder.btn !== mic) mic.textContent = hf.on ? "■" : "🎙";
  mic.classList.toggle("on", hf.on || recording);
}

// 字幕：语音对话里显示你刚说的话（带改正）和 AI 正在说的话；隐藏 AI 文字时只提示在说
function caption(who, ...nodes) {
  $(who === "you" ? "#vs-you" : "#vs-ai").replaceChildren(...nodes);
}
function captionAi(reply) {
  state.lastReply = reply;
  if (!reply) return caption("ai");
  caption("ai", textHidden() ? h("span", { class: "muted" }, "🔊 AI 在说（字幕已隐藏，点下面的 💬 显示）") : reply);
}

// 左上角的模式选择：免按键、隐藏 AI 文字
$("#vs-mode-btn").addEventListener("click", (e) => {
  e.stopPropagation();
  $("#vs-mode-menu").classList.toggle("hidden");
});
document.addEventListener("click", (e) => {
  if (!e.target.closest("#vs-mode-menu, #vs-mode-btn")) $("#vs-mode-menu").classList.add("hidden");
});
$("#vs-captions-btn").addEventListener("click", () => {
  const box = $("#hide-text-toggle");
  box.checked = !box.checked;
  box.dispatchEvent(new Event("change"));
  toast(box.checked ? "已隐藏 AI 文字，练听力" : "已显示 AI 文字");
});

// ---------- 语音对话：免按键模式 ----------

// 麦克风一直开着，按音量判断：开口 → 录，停顿约 1 秒 → 自动发送；AI 说话时开口会打断它
const SILENCE_MS = 1000;
const hf = { on: false, state: "off", floor: 0.01, preroll: [], chunks: [], speechStart: 0, voiceAt: 0, loud: 0 };
// 免按键的状态显示在全屏语音界面中间（voiceVisual）；麦克风按钮在开着时显示 ■，点一下结束
function hfUpdateButton() {
  $("#mic-btn").disabled = false;
  voiceVisual();
}

function hfSetState(s) {
  if (!hf.on) return;
  hf.state = s;
  hfUpdateButton();
}

function hfListen() {
  hf.preroll = [];
  hf.chunks = [];
  hfSetState("listening");
}

async function hfStart() {
  unlockAudio();
  stopPlayback();
  if (!(await startRecording(hfFrame))) return;
  hf.on = true;
  hf.floor = 0.01;
  hfListen();
}

function hfStop() {
  hf.on = false;
  hf.state = "off";
  stopRecording(false);
  stopPlayback();
  hfUpdateButton();
}

const rmsOf = (data) => Math.sqrt(data.reduce((s, x) => s + x * x, 0) / data.length);

function hfFrame(data) {
  if (!hf.on) return;
  const rms = rmsOf(data);
  const now = Date.now();
  const threshold = Math.max(0.012, hf.floor * 3);
  if (hf.state === "listening" || hf.state === "speaking") {
    hf.preroll.push(data); // 保留开口前一小段，免得第一个音被切掉
    if (hf.preroll.length > 5) hf.preroll.shift();
  }
  if (hf.state === "listening") {
    if (rms > threshold) {
      hf.chunks = [...hf.preroll];
      hf.speechStart = hf.voiceAt = now;
      hfSetState("capturing");
    } else {
      hf.floor = hf.floor * 0.95 + rms * 0.05; // 跟踪环境噪音
    }
  } else if (hf.state === "capturing") {
    hf.chunks.push(data);
    if (rms > threshold) hf.voiceAt = now;
    if (now - hf.voiceAt > SILENCE_MS || now - hf.speechStart > 60000) hfFinish();
  } else if (hf.state === "speaking") {
    // 插话要求更响、持续约 0.25 秒，减少把 AI 自己的声音当成插话
    hf.loud = rms > Math.max(0.04, hf.floor * 6) ? hf.loud + 1 : 0;
    if (hf.loud >= 3) {
      hf.loud = 0;
      stopPlayback();
      hf.chunks = [...hf.preroll];
      hf.speechStart = hf.voiceAt = now;
      hfSetState("capturing");
    }
  }
}

function hfFinish() {
  if (hf.voiceAt - hf.speechStart < 400) return hfListen(); // 太短，多半是杂音
  const length = hf.chunks.reduce((n, c) => n + c.length, 0);
  const samples = new Float32Array(length);
  let offset = 0;
  for (const c of hf.chunks) { samples.set(c, offset); offset += c.length; }
  hf.chunks = [];
  hfSetState("waiting");
  sendVoice(encodeWav(downsample(samples, recorder.ctx.sampleRate, 16000), 16000));
}

$("#hf-toggle").addEventListener("change", (e) => {
  try { localStorage.setItem("handsFree", e.target.checked ? "1" : ""); } catch {}
  if (!e.target.checked && hf.on) hfStop();
  if (e.target.checked) toast("免按键：点一下麦克风开始，之后直接说话即可。\n外放时 AI 的声音可能被当成你在说话，建议戴耳机。", 5000);
  hfUpdateButton();
});

$("#hide-text-toggle").addEventListener("change", (e) => {
  try { localStorage.setItem("showVoiceText", e.target.checked ? "" : "1"); } catch {}
  if (voiceOpen()) captionAi(state.lastReply);
  if (state.convId != null) openConversation(state.convId);
});

(function restoreVoiceOptions() {
  try {
    $("#hf-toggle").checked = localStorage.getItem("handsFree") === "1";
    $("#hide-text-toggle").checked = localStorage.getItem("showVoiceText") !== "1";
  } catch {}
  if ($("#hf-toggle").checked) hfUpdateButton();
})();

// ---------- 语音对话：AI 回复的听力按钮 ----------

const revealed = new Set(); // 本次打开后点过“显示文字”的消息

function renderSpokenReply(m, el) {
  const textBox = h("div", { class: "md" }, ...renderMarkdown(m.text));
  const hidden = textHidden() && !revealed.has(m.id);
  if (hidden) textBox.classList.add("hidden");
  const reveal = h("button", {
    onclick: () => { revealed.add(m.id); textBox.classList.remove("hidden"); reveal.remove(); },
  }, "显示文字");
  const misheard = h("button", {
    class: m.misheard ? "on" : null,
    title: m.recorded ? "这段已经记录过，标记后会直接记成“听不出”的 GAP" : "点“记录”时，这句会被整理成“听不出”的 GAP",
    onclick: async () => {
      let res;
      try {
        res = await api(`/api/messages/${m.id}/misheard`, jsonBody("POST", { value: !m.misheard }));
        m.misheard = res.misheard;
      } catch (err) {
        return toast(err.message, 4000);
      }
      misheard.classList.toggle("on", m.misheard);
      misheard.textContent = m.misheard ? "✓ 没听懂" : "没听懂";
      if (res.recorded?.length) toast("已记成“听不出”的 GAP");
      else if (m.misheard) toast("已标记，点“记录”时会整理成听力 GAP");
      else if (m.recorded) toast("已取消标记；已经记下的 GAP 可以在 GAP 页删除");
    },
  }, m.misheard ? "✓ 没听懂" : "没听懂");
  el.append(...[
    hidden && h("div", { class: "muted" }, "🔊 语音回复"),
    textBox,
    h("div", { class: "voice-actions" },
      h("button", { onclick: () => replayMessage(m, 1) }, "重播"),
      h("button", { onclick: () => replayMessage(m, 0.75) }, "慢速"),
      hidden && reveal,
      misheard),
  ].filter(Boolean));
}

// ---------- 记录 ----------

// 总的“记录”：一次整理所有还有未记录内容的对话（包括以前记录过、后来又接着聊的）
let recordPoll;

function updateRecordAllButton(pending, job) {
  const btn = $("#record-all-btn");
  if (job?.running) {
    btn.disabled = true;
    btn.textContent = `整理中 ${job.done}/${job.total}…`;
    return;
  }
  btn.disabled = !pending?.conversations;
  btn.textContent = pending?.conversations ? `📌 记录全部（${pending.conversations} 段对话）` : "📌 都记录好了";
}

async function refreshPendingRecord() {
  const res = await api("/api/record/pending").catch(() => null);
  if (!res) return;
  updateRecordAllButton(res, res.job);
  if (res.job.running) pollRecordAll();
}

function pollRecordAll() {
  clearTimeout(recordPoll);
  recordPoll = setTimeout(async () => {
    const job = await api("/api/record/status").catch(() => null);
    if (!job) return pollRecordAll();
    if (job.running) {
      updateRecordAllButton(null, job);
      return pollRecordAll();
    }
    showRecordSummary(job);
    loadConversations();
    refreshOverview();
    if (state.convId != null && currentPage === "chat") openConversation(state.convId); // 正在看的对话也刷新出记录卡片
  }, 1500);
}

function showRecordSummary(job) {
  const s = job.summary || {};
  const parts = [["new", "新增"], ["observing", "观察中"], ["upgraded", "升级"], ["again", "再次遇到"], ["merged", "补充"],
    ["reviewed", "对话中复习"]]
    .filter(([k]) => s[k]).map(([k, name]) => `${name} ${s[k]} 项`);
  const text = `✅ 整理了 ${job.total} 段对话：${parts.length ? parts.join(" · ") : "没有发现新的 GAP"}`
    + (job.delete_after ? `；删除了 ${job.deleted} 段` : "");
  const failed = job.failed.length
    ? `；${job.failed.length} 段整理失败${job.delete_after ? "，没有删除" : ""}，可以再点一次「记录」重试` : "";
  $("#record-all-result").replaceChildren(h("div", { class: "notice" },
    h("span", {}, text + failed),
    parts.length ? h("button", { onclick: () => showTab("gaps") }, "去 GAP 页看") : null,
    h("button", { class: "ghost", onclick: () => $("#record-all-result").replaceChildren() }, "✕")));
  toast(text, 4000);
}

$("#record-all-btn").addEventListener("click", async () => {
  try {
    $("#record-all-result").replaceChildren();
    const job = await api("/api/record/all", { method: "POST" });
    updateRecordAllButton(null, job);
    pollRecordAll(); // 很快就整理完时，下一次查询会直接拿到结果并显示汇总
  } catch (err) {
    toast(err.message, 5000);
  }
});

// ---------- GAP 渲染（列表与复习共用） ----------

const STATUS_NAMES = { active: "学习中", observing: "观察中", solved: "已解决" };

// 对话里顺带复习的结果：下次什么时候复习
function describeNext(g) {
  if (g.status === "solved") return "已解决 🎉";
  if (!g.due_at) return "";
  const days = Math.round((new Date(g.due_at) - new Date(new Date().toDateString())) / 86400000);
  return days <= 1 ? "明天再复习" : `${days} 天后复习`;
}

function describeResult(g) {
  const what = `${g.unit}（${g.gap_type}）`;
  if (g.review === "pass") return `✅ 自己用对了 · ${what} · ${describeNext(g)}`;
  if (g.review === "used") return `📝 自己用对了 · ${what} · 还没到复习时间，只记一笔`;
  if (g.review === "fail") return `❌ 又没用对 · ${what} · ${describeNext(g)}`;
  if (g.status === "observing") return `👀 观察中 · ${what}`;
  if (g.upgraded && !g.is_new) return `⬆️ 升级为学习中 · ${what}`;
  if (g.merged) return `➕ 补充 · ${what}`;
  return `${g.is_new ? "🆕 新增" : "🔁 再次遇到"} · ${what}`;
}

function renderAttempts(attempts) {
  return attempts.map((a) =>
    h("div", { class: "attempt" }, `“${a.text}”`,
      ...a.errors.map((e) => h("span", { class: "err" }, ` · ${e.point}${e.note ? "：" + e.note : ""}`))));
}

function renderEncounter(e) {
  const label = (t) => h("span", { class: "label" }, t);
  const meta = [e.created_at.slice(0, 10), e.strength === "weak" && "弱证据", e.evidence_kind].filter(Boolean).join(" · ");
  return h("div", { class: "occ" },
    h("div", {}, label(meta)),
    e.scene && h("div", {}, label("情景："), e.scene),
    e.source_text && h("div", {}, label("原句："), e.source_text),
    e.image_url && h("img", { src: e.image_url, alt: "原图" }),
    e.audio_url && h("audio", { src: e.audio_url, controls: "", preload: "none" }),
    e.clip_url && h("div", { class: "clip" }, label("🎧 原声："), h("audio", { src: e.clip_url, controls: "", preload: "none" })),
    e.question && h("div", {}, label("卡在哪里："), e.question),
    e.attempts.length > 0 && h("div", {}, label("我的尝试："), ...renderAttempts(e.attempts)),
    e.clarified && h("div", {}, label("弄清楚了："), e.clarified),
    h("div", { class: "label" }, `程度：${e.level}`),
    e.material && h("button", { class: "ghost small-link", onclick: () => openMaterial(e.material.id, e.material.seg) },
      `📚 《${e.material.title}》${e.material.pos ? " · " + e.material.pos : ""} 查看原文 ›`),
    e.conversation_id && h("button", { class: "ghost small-link", onclick: () => openConversationFromGap(e.conversation_id) }, "查看原对话 ›"));
}

function renderGapHead(g) {
  return [
    h("span", { class: "anchor" }, g.unit.display),
    g.unit.sense && h("span", { class: "muted" }, `（${g.unit.sense}）`),
    h("span", { class: "tag" }, g.gap_type),
    ...g.skills.map((s) => h("span", { class: "tag" }, s)),
    g.status !== "active" && h("span", { class: "tag" }, STATUS_NAMES[g.status]),
    g.encounters.length > 1 && h("span", { class: "tag" }, `遇到 ${g.encounters.length} 次`),
    g.unit.possible_dup_of && h("span", { class: "tag warn" }, "可能重复"),
  ];
}

// ---------- GAP 列表：按单元分组 ----------

const GAP_TYPES = ["看不懂", "不会用", "说错写错", "听不出", "分不清"];
const SKILLS = ["读", "听", "说", "写"];
const UNIT_TYPE_NAMES = { word: "单词", chunk: "词块", expression: "表达", grammar: "语法", pronunciation: "发音" };
const MODE_NAMES = { self: "自评", text: "打字", voice: "语音", manual: "手动", chat: "对话中" };
const gapState = { all: [], open: new Set() }; // open：展开着的 GAP，刷新后保持展开

const unitLabel = (u) => (u.sense ? `${u.display}（${u.sense}）` : u.display);

// 被忽略单元下的观察只在「已忽略」里出现
function gapInFilter(g, status) {
  if (status === "ignored") return g.unit.ignored;
  if (g.unit.ignored && g.status === "observing") return false;
  return !status || g.status === status;
}

function matchesSearch(g, q) {
  if (!q) return true;
  const text = [g.unit.display, g.unit.sense, g.unit.key, g.recall_question, g.answer,
    ...g.encounters.flatMap((e) => [e.scene, e.source_text, e.question, ...e.attempts.map((a) => a.text)])];
  return text.filter(Boolean).join("\n").toLowerCase().includes(q);
}

const lastSeen = (grp) => grp.gaps.flatMap((g) => [g.updated_at, ...g.encounters.map((e) => e.created_at)]).sort().pop();
const nextDue = (grp) => grp.gaps.filter((g) => g.status === "active").map((g) => g.due_at || "").sort()[0] ?? "9999";
const seenCount = (grp) => grp.gaps.reduce((n, g) => n + g.encounters.length, 0);
const SORTERS = {
  recent: (a, b) => lastSeen(b).localeCompare(lastSeen(a)),
  due: (a, b) => nextDue(a).localeCompare(nextDue(b)) || lastSeen(b).localeCompare(lastSeen(a)),
  count: (a, b) => seenCount(b) - seenCount(a) || lastSeen(b).localeCompare(lastSeen(a)),
};

async function loadGaps() {
  gapState.all = await api("/api/gaps");
  renderGaps();
}

function renderGaps() {
  const status = $("#gap-status").value;
  const skill = $("#gap-skill").value;
  const q = $("#gap-search").value.trim().toLowerCase();
  const base = gapState.all.filter((g) => (!skill || g.skills.includes(skill)) && matchesSearch(g, q));
  for (const opt of $("#gap-status").options) {
    opt.textContent = `${opt.dataset.label} (${base.filter((g) => gapInFilter(g, opt.value)).length})`;
  }
  const groups = new Map();
  for (const g of base.filter((g) => gapInFilter(g, status))) {
    if (!groups.has(g.unit.id)) groups.set(g.unit.id, { unit: g.unit, gaps: [] });
    groups.get(g.unit.id).gaps.push(g);
  }
  const box = $("#gap-list");
  box.replaceChildren(...[...groups.values()].sort(SORTERS[$("#gap-sort").value]).map(renderUnitGroup));
  if (!groups.size) {
    box.append(h("div", { class: "empty" }, gapState.all.length ? "没有符合条件的 GAP。" : "还没有 GAP。在对话里提问或聊天，然后点右上角的「📌 记录」。"));
  }
}
$("#gap-search").addEventListener("input", renderGaps);
["#gap-status", "#gap-skill", "#gap-sort"].forEach((sel) => $(sel).addEventListener("change", renderGaps));

function renderUnitGroup({ unit, gaps }) {
  const tools = h("div", { class: "unit-tools hidden" });
  const hiddenCount = unit.gap_types.length - gaps.length;
  return h("div", { class: "gap unit" },
    h("div", { class: "head" },
      h("span", { class: "anchor" }, unit.display),
      unit.sense && h("span", { class: "muted" }, `（${unit.sense}）`),
      h("span", { class: "tag" }, UNIT_TYPE_NAMES[unit.type] || unit.type),
      unit.ignored && h("span", { class: "tag" }, "已忽略"),
      h("button", {
        class: "ghost more-btn", title: "改名、合并、忽略",
        onclick: () => { if (!tools.classList.toggle("hidden")) tools.replaceChildren(...renderUnitTools(unit)); },
      }, "⋯")),
    unit.possible_dup_of && h("div", { class: "notice" },
      h("span", {}, `可能和「${unit.possible_dup_display}」重复`),
      h("button", { onclick: () => mergeUnit(unit, unit.possible_dup_of, unit.possible_dup_display) }, "合并过去"),
      h("button", { onclick: () => patchUnit(unit, { not_duplicate: true }, "已标记为不重复") }, "不是重复")),
    tools,
    ...gaps.map(renderGapItem),
    hiddenCount > 0 && h("div", { class: "muted more-gaps" }, `另有 ${hiddenCount} 张卡不在当前筛选中`));
}

function renderUnitTools(unit) {
  const display = h("input", { value: unit.display });
  const sense = h("input", { value: unit.sense || "", placeholder: "如：师范" });
  const mergeArea = h("div");
  const save = () => patchUnit(unit, { display: display.value, sense: unit.type === "word" ? sense.value : undefined }, "已保存");
  return [
    h("div", { class: "edit-row" },
      h("label", {}, "名称 ", display),
      unit.type === "word" && h("label", {}, "义项 ", sense)),
    h("div", { class: "actions" },
      h("button", { class: "primary", onclick: save }, "保存名称"),
      h("button", { onclick: () => mergeArea.replaceChildren(renderMergePicker(unit)) }, "合并到…"),
      h("button", {
        onclick: () => patchUnit(unit, { ignored: !unit.ignored }, unit.ignored ? "已取消忽略" : "已忽略：以后只有明确用错或提问才会记录"),
      }, unit.ignored ? "取消忽略" : "忽略")),
    h("p", { class: "muted" }, "忽略：以后弱证据（随口一问、AI 顺带指出的小错）不再记录；明确用错、明确提问仍会记录。"),
    mergeArea,
  ];
}

function renderMergePicker(unit) {
  const units = [...new Map(gapState.all.map((g) => [g.unit.id, g.unit])).values()].filter((u) => u.id !== unit.id);
  const search = h("input", { type: "search", placeholder: "搜索要合并到的单元" });
  const results = h("div", { class: "pick-list" });
  const show = () => {
    const q = search.value.trim().toLowerCase();
    const hits = units.filter((u) => !q || unitLabel(u).toLowerCase().includes(q) || u.key.includes(q)).slice(0, 8);
    results.replaceChildren(...hits.map((u) =>
      h("button", { class: "pick", onclick: () => mergeUnit(unit, u.id, unitLabel(u)) },
        unitLabel(u), h("span", { class: "muted" }, `  ${UNIT_TYPE_NAMES[u.type] || ""}`))));
    if (!hits.length) results.append(h("div", { class: "muted" }, "没有匹配的单元"));
  };
  search.addEventListener("input", show);
  show();
  setTimeout(() => search.focus());
  return h("div", { class: "merge-picker" },
    h("div", { class: "muted" }, `把「${unitLabel(unit)}」合并到：`), search, results);
}

async function mergeUnit(unit, intoId, intoLabel) {
  if (!confirm(`把「${unitLabel(unit)}」合并到「${intoLabel}」？\n\n两边的遭遇和复习记录合在一起，同类型的卡片合成一张，复习进度取较慢的一边。合并后保留「${intoLabel}」这个名称。`)) return;
  try {
    await api(`/api/units/${unit.id}/merge`, jsonBody("POST", { into: intoId }));
  } catch (e) {
    return toast(e.message, 4000);
  }
  toast("已合并");
  loadGaps();
}

async function patchUnit(unit, body, message) {
  try {
    await api(`/api/units/${unit.id}`, jsonBody("PATCH", body));
  } catch (e) {
    return toast(e.message, 4000);
  }
  toast(message);
  loadGaps();
}

function renderGapItem(g) {
  const detail = h("div", { class: gapState.open.has(g.id) ? "" : "hidden" });
  const fill = () => detail.replaceChildren(...renderGapDetail(g).filter(Boolean));
  if (gapState.open.has(g.id)) fill();
  const toggle = () => {
    if (detail.classList.toggle("hidden")) gapState.open.delete(g.id);
    else { gapState.open.add(g.id); fill(); }
  };
  return h("div", { class: "gap-item" },
    h("div", { class: "head", onclick: toggle },
      h("span", { class: "tag" }, g.gap_type),
      ...g.skills.map((s) => h("span", { class: "tag" }, s)),
      h("span", { class: `tag status-${g.status}` }, STATUS_NAMES[g.status]),
      g.encounters.length > 1 && h("span", { class: "tag" }, `遇到 ${g.encounters.length} 次`),
      g.status === "active" && h("span", { class: "muted" }, `${g.streak}/${g.solve_streak} · ${describeDue(g)}复习`)),
    h("div", { class: "question", onclick: toggle }, g.recall_question),
    detail);
}

function renderGapDetail(g) {
  const [actionName, nextStatus] = {
    observing: ["加入复习", "active"],
    active: ["标为已解决", "solved"],
    solved: ["重新学习", "active"],
  }[g.status];
  const editArea = h("div");
  const progress = g.status === "active"
    ? `连续答对 ${g.streak}/${g.solve_streak} · 下次复习：${describeDue(g)} · 程度：${g.mastery}`
    : `程度：${g.mastery}`;
  return [
    h("div", { class: "core" }, g.answer),
    h("div", { class: "muted" }, progress),
    ...g.encounters.map(renderEncounter),
    g.reviews.length > 0 && renderReviewHistory(g.reviews),
    editArea,
    h("div", { class: "actions" },
      h("button", { onclick: () => setGapStatus(g, nextStatus) }, actionName),
      h("button", { onclick: () => editArea.replaceChildren(renderGapEditor(g, editArea)) }, "编辑"),
      h("button", { class: "btn-bad", onclick: () => deleteGap(g) }, "删除")),
  ];
}

function describeReview(r) {
  if (r.verdict === "solved") return "标为已解决";
  if (r.mode === "self") return r.verdict === "pass" ? "想起来了" : "没想起来";
  if (r.mode === "chat") return { pass: "✅ 自己用对了", used: "📝 自己用对了（还没到期，只记一笔）", fail: "❌ 又没用对" }[r.verdict] || r.verdict;
  return VERDICTS[r.verdict] || r.verdict;
}

function renderReviewHistory(reviews) {
  return h("div", { class: "occ" },
    h("div", { class: "label" }, "复习记录（最近 10 次）"),
    ...reviews.slice().reverse().map((r) => h("div", { class: "review-row" },
      h("span", { class: "muted" }, `${r.created_at.slice(5, 10).replace("-", "/")} ${MODE_NAMES[r.mode] || r.mode}　`),
      describeReview(r),
      r.disputed && h("span", { class: "muted" }, "（纠正过 AI）"),
      r.answer_text && h("span", { class: "muted" }, `　“${r.answer_text}”`),
      r.mode === "chat" && r.conversation_id && h("button", { class: "ghost small-link",
        onclick: () => openConversationFromGap(r.conversation_id) }, "查看对话 ›"))));
}

function renderGapEditor(g, area) {
  const question = h("textarea", { class: "answer-input", rows: "2" }, g.recall_question);
  const answer = h("textarea", { class: "answer-input", rows: "3" }, g.answer);
  const type = h("select", {}, ...GAP_TYPES.map((t) => h("option", { value: t, selected: t === g.gap_type ? "" : null }, t)));
  const boxes = SKILLS.map((s) => h("input", { type: "checkbox", value: s, checked: g.skills.includes(s) ? "" : null }));
  const save = async () => {
    const checked = boxes.filter((b) => b.checked).map((b) => b.value);
    // 第一项是主类别：原来的主类别仍勾选时保持在最前
    const skills = [...g.skills.filter((s) => checked.includes(s)), ...checked.filter((s) => !g.skills.includes(s))];
    if (!skills.length) return toast("至少选一个类别");
    const merging = type.value !== g.gap_type && g.unit.gap_types.includes(type.value);
    if (merging && !confirm(`这个单元已经有「${type.value}」卡片，改类型后两张会合成一张（复习进度取较慢的一边），继续？`)) return;
    let res;
    try {
      res = await api(`/api/gaps/${g.id}`, jsonBody("PATCH", {
        recall_question: question.value, answer: answer.value, gap_type: type.value, skills,
      }));
    } catch (e) {
      return toast(e.message, 4000);
    }
    toast(res.merged ? `已和原有的「${type.value}」卡片合并` : "已保存");
    gapState.open.add(res.id);
    loadGaps();
  };
  return h("div", { class: "editor" },
    h("div", { class: "label" }, "回忆问题（卡片正面）"), question,
    h("div", { class: "label" }, "答案（卡片背面）"), answer,
    h("div", { class: "edit-row" },
      h("label", {}, "类型 ", type),
      ...SKILLS.map((s, i) => h("label", { class: "check" }, boxes[i], s))),
    h("div", { class: "actions" },
      h("button", { class: "primary", onclick: save }, "保存"),
      h("button", { onclick: () => area.replaceChildren() }, "取消")));
}

async function setGapStatus(g, status) {
  await api(`/api/gaps/${g.id}`, jsonBody("PATCH", { status }));
  toast(`已设为${STATUS_NAMES[status]}`);
  loadGaps();
}

async function deleteGap(g) {
  if (!confirm(`删除「${g.unit.display}（${g.gap_type}）」及其所有遭遇记录？`)) return;
  await api(`/api/gaps/${g.id}`, { method: "DELETE" });
  gapState.open.delete(g.id);
  loadGaps();
}

function openConversationFromGap(convId) {
  showTab("learn");
  openConversation(convId);
}

// ---------- 复习 ----------

const VERDICTS = { pass: "✅ 通过", partial: "🟡 基本通过", fail: "❌ 未通过" };
const ANSWERABLE = ["不会用", "说错写错", "听不出"]; // 默认要作答、由 AI 判卷的卡片

function describeDue(gap) {
  if (gap.status === "solved") return "已解决 🎉";
  if (!gap.due_at) return "今天";
  const days = Math.round((new Date(gap.due_at) - new Date(new Date().toDateString())) / 86400000);
  return days <= 0 ? "今天" : days === 1 ? "明天" : `${days} 天后`;
}

// 卡片正面是回忆问题；听不出的先听录音（资料里截下的原声优先），看不懂的附上原图
function renderCardFront(gap, latest) {
  const label = (t) => h("span", { class: "label" }, t);
  const front = [h("div", { class: "prompt-big" }, gap.recall_question)];
  const sound = gap.encounters.findLast((e) => e.clip_url)?.clip_url || latest?.audio_url;
  if (gap.gap_type === "听不出" && sound) {
    front.push(h("audio", { src: sound, controls: "", preload: "auto" }));
    front.push(h("p", { class: "muted" }, "先听，再把听到的内容写下来。"));
  } else if (gap.gap_type === "听不出" && (latest?.source_text || gap.answer)) {
    // 原来的录音随对话删掉了：按原文重新合成来播放
    const text = latest?.source_text || gap.answer;
    front.push(h("button", { class: "speak-btn", onclick: (e) => readAloud(text, e.currentTarget) }, "🔊 播放"));
    front.push(h("p", { class: "muted" }, "先听，再把听到的内容写下来。"));
  } else if (gap.gap_type === "不会用" || gap.gap_type === "说错写错") {
    if (latest?.scene) front.push(h("div", {}, label("情景："), latest.scene));
    front.push(h("p", { class: "muted" }, "用英文说出来或写下来，AI 会帮你判断对不对、自不自然。"));
  } else {
    if (latest?.image_url) front.push(h("img", { src: latest.image_url, alt: "原图", style: "max-width:100%;border-radius:8px" }));
    if (latest?.scene) front.push(h("div", {}, label("情景："), latest.scene));
    front.push(h("p", { class: "muted" }, "先回忆，再翻开看答案。"));
  }
  return front;
}

function renderCardBack(gap) {
  return h("div", { class: "answer" },
    h("div", { class: "head" }, ...renderGapHead(gap)),
    h("div", { class: "core" }, gap.answer),
    ...gap.encounters.map(renderEncounter));
}

async function loadReview(ahead = false) {
  const res = await api(`/api/review/next${ahead ? "?ahead=true" : ""}`);
  $("#review-remaining").textContent = `今天到期 ${res.due} 张`;
  const box = $("#review-card");
  const gap = res.gap;
  if (!gap) {
    box.replaceChildren(h("div", { class: "empty" },
      res.active ? "今天的复习完成了 🎉" : "还没有学习中的 GAP。在对话里提问或聊天，然后点右上角的「📌 记录」。",
      res.active ? h("div", {}, h("button", { onclick: () => loadReview(true) }, "提前复习下一张")) : null));
    return;
  }
  const latest = gap.encounters[gap.encounters.length - 1];
  const card = h("div", { class: "card" },
    h("div", { class: "prompt" }, ...renderCardFront(gap, latest)),
    h("div", { class: "muted" }, `连续答对 ${gap.streak}/${gap.solve_streak} · 程度：${gap.mastery}${ahead && res.due === 0 ? " · 提前复习" : ""}`));
  const area = h("div", {});
  card.append(area);
  box.replaceChildren(card);

  const next = () => loadReview(ahead && res.due === 0);
  const showSelfRate = () => {
    area.replaceChildren(
      renderCardBack(gap),
      h("div", { class: "actions" },
        h("button", { class: "btn-bad", onclick: () => submitSelf(gap, "forgot", next) }, "没想起来"),
        h("button", { class: "btn-ok", onclick: () => submitSelf(gap, "remembered", next) }, "想起来了"),
        h("button", { onclick: () => markSolved(gap, next) }, "已解决")));
  };
  const showAnswerBox = () => area.replaceChildren(renderAnswerBox(gap, area, next, showSelfRate));

  if (ANSWERABLE.includes(gap.gap_type)) {
    showAnswerBox();
  } else {
    area.append(h("div", { class: "actions" },
      h("button", { class: "primary", onclick: showSelfRate }, "翻开答案"),
      h("button", { onclick: showAnswerBox }, "我要作答")));
  }
}

function renderAnswerBox(gap, area, next, showSelfRate) {
  const input = h("textarea", { rows: "2", class: "answer-input", placeholder: gap.gap_type === "听不出" ? "写下你听到的内容" : "在这里写下你的答案" });
  const submitBtn = h("button", { class: "primary" }, "提交");
  const micBtn = h("button", {}, "🎙 语音作答");
  const busy = (on) => {
    submitBtn.disabled = micBtn.disabled = on;
    submitBtn.textContent = on ? "AI 判卷中…" : "提交";
  };
  const send = async (form) => {
    busy(true);
    try {
      const res = await api(`/api/review/${gap.id}/answer`, { method: "POST", body: form });
      area.replaceChildren(renderJudgement(res, next));
    } catch (err) {
      toast(err.message, 5000);
      busy(false);
    }
  };
  submitBtn.addEventListener("click", () => {
    if (!input.value.trim()) return toast("先写下你的答案");
    const form = new FormData();
    form.append("text", input.value.trim());
    send(form);
  });
  micBtn.addEventListener("click", async () => {
    const wav = await toggleRecording(micBtn, "🎙 语音作答", "点一下提交");
    if (!wav) return;
    const form = new FormData();
    form.append("audio", wav, "answer.wav");
    send(form);
  });
  return h("div", {},
    input,
    h("div", { class: "actions" }, submitBtn, gap.gap_type !== "听不出" && micBtn),
    h("button", { class: "ghost small-link", onclick: showSelfRate }, "不作答，直接看答案"));
}

function renderJudgement(res, next) {
  const { attempt, gap } = res;
  const fb = attempt.feedback || {};
  const badge = h("div", { class: `verdict verdict-${attempt.verdict}` }, VERDICTS[attempt.verdict]);
  const box = h("div", {},
    badge,
    attempt.mode === "voice" && h("div", {}, h("span", { class: "label" }, "你说的："), attempt.answer_text),
    attempt.audio_url && h("audio", { src: attempt.audio_url, controls: "", preload: "none" }),
    fb.comment && h("div", { class: "core" }, fb.comment),
    ...(fb.issues || []).map((i) => h("div", { class: "err" }, `· ${i.text ? "“" + i.text + "” " : ""}${i.note}（${i.point}）`)),
    fb.corrected && fb.corrected !== attempt.answer_text && h("div", {}, h("span", { class: "label" }, "改正："), fb.corrected),
    fb.natural && h("div", {}, h("span", { class: "label" }, "更地道："), fb.natural),
    res.new_errors?.length > 0 && h("div", { class: "muted" }, "👀 新发现的问题已记为观察：" + res.new_errors.map((e) => e.unit).join("、")));
  const status = h("div", { class: "muted" }, `连续答对 ${gap.streak}/${gap.solve_streak} · 下次复习：${describeDue(gap)}`);
  const disputeArea = h("div", {});
  const disputeBtn = h("button", { class: "ghost small-link", onclick: () => {
    const reason = h("input", { type: "text", placeholder: "（选填）为什么判错了？", class: "answer-input" });
    const choose = (v) => async () => {
      try {
        const r = await api(`/api/review/attempts/${attempt.id}/dispute`, jsonBody("POST", { verdict: v, reason: reason.value }));
        badge.className = `verdict verdict-${v}`;
        badge.textContent = `${VERDICTS[v]}（已按你的判定计入）`;
        status.textContent = `连续答对 ${r.gap.streak}/${r.gap.solve_streak} · 下次复习：${describeDue(r.gap)}`;
        disputeArea.replaceChildren(h("div", { class: "muted" }, "已记下，开发者审核后会用来改进判卷。"));
      } catch (err) {
        toast(err.message, 5000);
      }
    };
    disputeArea.replaceChildren(
      h("div", { class: "label" }, "你认为应该是："),
      h("div", { class: "actions" },
        ...Object.entries(VERDICTS).filter(([v]) => v !== attempt.ai_verdict)
          .map(([v, name]) => h("button", { onclick: choose(v) }, name))),
      reason);
    disputeBtn.remove();
  } }, "AI 判错了？");
  box.append(status, disputeBtn, disputeArea, renderCardBack(gap),
    h("div", { class: "actions" }, h("button", { class: "primary", onclick: next }, "下一张")));
  return box;
}

async function submitSelf(gap, result, next) {
  const res = await api(`/api/review/${gap.id}/self`, jsonBody("POST", { result }));
  toast(res.gap.status === "solved" ? `连续答对 ${res.gap.solve_streak} 次，「${gap.unit.display}」已解决 🎉` : `下次复习：${describeDue(res.gap)}`);
  next();
}

async function markSolved(gap, next) {
  await api(`/api/gaps/${gap.id}`, jsonBody("PATCH", { status: "solved" }));
  toast(`「${gap.unit.display}」已解决，不再出现`);
  next();
}

// ---------- 导出 ----------



// ---------- 对话：格式显示 ----------

// 只支持常用的几种格式：加粗、行内代码、标题、列表、分隔线。逐个建元素，不用 innerHTML
function renderInline(text) {
  return text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`|\*[^*\s](?:[^*\n]*[^*\s])?\*)/).filter(Boolean).map((part) => {
    if (part.length > 4 && part.startsWith("**") && part.endsWith("**")) return h("strong", {}, part.slice(2, -2));
    if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) return h("code", {}, part.slice(1, -1));
    if (part.length > 2 && part.startsWith("*") && part.endsWith("*")) return h("em", {}, part.slice(1, -1));
    return part;
  });
}

function renderMarkdown(text) {
  const blocks = [];
  let list = null;
  for (const line of text.split("\n")) {
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    const num = line.match(/^\s*(\d+)[.)、]\s+(.*)$/);
    if (bullet || num) {
      const tag = bullet ? "UL" : "OL";
      if (!list || list.tagName !== tag) {
        list = h(tag.toLowerCase(), num ? { start: num[1] } : {});
        blocks.push(list);
      }
      list.append(h("li", {}, ...renderInline(bullet ? bullet[1] : num[2])));
      continue;
    }
    list = null;
    if (!line.trim()) continue;
    const head = line.match(/^#{1,6}\s+(.*)$/);
    if (head) blocks.push(h("p", { class: "md-h" }, ...renderInline(head[1])));
    else if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) blocks.push(h("hr"));
    else blocks.push(h("p", {}, ...renderInline(line)));
  }
  return blocks;
}

// 朗读前去掉格式符号，免得被读出来（和服务端 tts.speakable 一致）
const stripMarkdown = (text) =>
  text.replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/^[ \t]*(#{1,6}|>+|[-+•*])[ \t]+/gm, "")
    .replace(/(^|[^\w])(_{1,3})(?=\S)(.+?)(?<=\S)\2(?!\w)/g, "$1$3")
    .replace(/[*`]+|~~/g, "")
    .replace(/[ \t]{2,}/g, " ")
    .trim();

// 「朗读」：和语音对话一样流式合成，收到第一小段声音就开始播；再点一次停止
let reading = null; // { btn, label, turn, ctrl }

function stopReading() {
  if (!reading) return;
  const r = reading;
  reading = null;
  r.ctrl.abort();
  if (r.btn) r.btn.textContent = r.label;
  stopPlayback();
}

async function readAloud(text, btn) {
  unlockAudio();
  if (reading) {
    const same = reading.btn && reading.btn === btn;
    stopReading();
    if (same) return;
  }
  const plain = stripMarkdown(text);
  if (state.status.tts !== "server") return speak(plain);
  stopPlayback();
  const turn = ++speech.turn;
  const r = (reading = { btn, label: btn?.textContent, turn, ctrl: new AbortController() });
  if (btn) btn.textContent = "⏹ 停止";
  let got = false;
  pcm.streaming = true;
  try {
    const res = await fetch("/api/tts/stream", { ...jsonBody("POST", { text: plain }), signal: r.ctrl.signal });
    if (!res.ok) throw new Error("server tts unavailable");
    await readEvents(res, (ev) => {
      if (ev.type === "cached") {
        got = true;
        enqueueSpeech({ url: ev.audio_url }, turn);
      } else if (ev.type === "pcm") {
        got = true;
        playPcm(ev.data, ev.rate, turn);
      } else if (ev.type === "error" && !got) {
        throw new Error(ev.detail);
      }
    });
  } catch {
    // 服务端合成失败时退回设备朗读；用户自己点了停止就不读了
    if (!got && !r.ctrl.signal.aborted && reading === r) speak(plain);
  } finally {
    if (turn === speech.turn) {
      pcm.streaming = false;
      checkIdle();
    }
  }
  await playbackIdle();
  if (reading === r) {
    reading = null;
    if (btn) btn.textContent = r.label;
  }
}

// ---------- 对话：流式发送 ----------

const nearBottom = () => window.innerHeight + window.scrollY >= document.body.scrollHeight - 160;

async function readEvents(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      if (chunk.startsWith("data: ")) onEvent(JSON.parse(chunk.slice(6)));
    }
  }
}

function setSending(on) {
  state.sending = on;
  updateActionBtn();
}

// 发一条消息（文字、截图、语音输入可以一起发）：先显示自己的消息，AI 回答边生成边显示；失败时可以重试
async function sendText(text, image = null, audio = null, { check = true } = {}) {
  if (state.sending) return toast("等 AI 回答完再发");
  const first = !$("#messages .msg");
  setSending(true);
  let convId;
  try {
    convId = await ensureConversation(); // 新对话：发第一条消息时才创建
  } catch (err) {
    setSending(false);
    return toast(err.message, 5000);
  }
  $("#welcome").classList.add("hidden");
  let userEl = appendMessage({ role: "user", text, image_url: image ? URL.createObjectURL(image) : null,
    audio_url: audio ? URL.createObjectURL(audio) : null });
  let saved = null; // 服务器存好的这条消息
  let heard = audio ? h("div", { class: "muted" }, "识别中…") : null;
  if (heard) userEl.append(heard);
  const aiEl = h("div", { class: "msg assistant" }, h("span", { class: "muted" }, "思考中…"));
  $("#messages").append(aiEl);
  scrollToBottom();

  const form = new FormData();
  form.append("text", text);
  if (image) form.append("image", image);
  if (audio) form.append("audio", audio, "speech.wav");
  if (!check) form.append("check", "false");
  let reply = "";
  try {
    const res = await fetch(`/api/conversations/${convId}/messages/stream`, { method: "POST", body: form });
    if (res.status === 401) return (location.href = "/login");
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `请求失败（${res.status}）`);
    }
    await readEvents(res, (ev) => {
      if (ev.type === "user") {
        saved = ev.message;
      } else if (ev.type === "correction" && saved) {
        const el = buildMessage({ ...saved, text: ev.text, correction: ev.correction });
        userEl.replaceWith(el);
        userEl = el;
        heard = null;
      } else if (ev.type === "delta") {
        reply += ev.text;
        const stick = nearBottom();
        aiEl.replaceChildren(h("div", { class: "md" }, ...renderMarkdown(reply)));
        if (stick) scrollToBottom();
      } else if (ev.type === "transcript" && heard) {
        heard.textContent = ev.text || "（没识别出文字，AI 照样听了原声）";
        heard.className = ev.text ? "" : "muted";
      } else if (ev.type === "done") {
        aiEl.replaceWith(buildMessage(ev.message));
        state.pending = true;
        setTopbar();
      } else if (ev.type === "error") {
        if (!reply) throw new Error(ev.detail);
        toast(`回答中断了：${ev.detail}`, 5000); // 已生成的部分会保存
      }
    });
    if (first) {
      refreshTitleLater(convId);
      loadConversations();
    }
  } catch (err) {
    aiEl.remove();
    if (!reply && isNoSpeech(err)) {
      userEl.remove(); // 没人说话：这条语音不留，重说就行
    } else if (!reply) {
      heard?.remove();
      markFailed(userEl, text, image, audio, check);
    }
    toast(err instanceof TypeError ? "网络连接失败，请检查网络后重试" : err.message, 5000);
  } finally {
    setSending(false);
  }
}

function markFailed(userEl, text, image, audio, check = true) {
  userEl.classList.add("failed");
  userEl.append(h("button", {
    class: "retry-btn",
    onclick: () => { userEl.remove(); sendText(text, image, audio, { check }); },
  }, "发送失败，点这里重试"));
}

// 第一轮回答后 AI 会在后台起标题，过几秒取回来
function refreshTitleLater(convId) {
  setTimeout(async () => {
    if (state.convId !== convId) return;
    const conv = await api(`/api/conversations/${convId}`).catch(() => null);
    if (conv && state.convId === convId) {
      state.title = conv.title;
      setTopbar();
      loadConversations();
    }
  }, 6000);
}

// ---------- 对话：选中文字后追问、朗读 ----------

function currentSelection() {
  const sel = window.getSelection();
  const text = sel.toString().trim();
  if (!text || text.length > 300 || !sel.rangeCount) return null;
  const node = sel.anchorNode;
  const el = node && (node.nodeType === 1 ? node : node.parentElement);
  if (!el?.closest("#messages .msg")) return null;
  return { text, rect: sel.getRangeAt(0).getBoundingClientRect() };
}

function updateSelBar() {
  const bar = $("#sel-bar");
  const s = currentPage === "chat" && !voiceOpen() && currentSelection();
  if (!s) return bar.classList.add("hidden");
  bar.dataset.text = s.text;
  bar.classList.remove("hidden");
  const left = Math.min(Math.max(8, s.rect.left + s.rect.width / 2 - bar.offsetWidth / 2), window.innerWidth - bar.offsetWidth - 8);
  bar.style.left = `${left}px`;
  bar.style.top = `${Math.min(s.rect.bottom + 10, window.innerHeight - 150)}px`;
}
let selTimer;
document.addEventListener("selectionchange", () => {
  clearTimeout(selTimer);
  selTimer = setTimeout(updateSelBar, 250);
});
// 按下按钮时不让浏览器清掉选区
$("#sel-bar").addEventListener("pointerdown", (e) => e.preventDefault());
$("#sel-bar").addEventListener("click", (e) => {
  const act = e.target.closest("button")?.dataset.act;
  const text = $("#sel-bar").dataset.text;
  if (!act || !text) return;
  $("#sel-bar").classList.add("hidden");
  if (act === "ask") {
    window.getSelection().removeAllRanges();
    sendText(`“${text}” 在这里是什么意思？怎么用？`);
  } else {
    readAloud(text);
  }
});

// ---------- 对话：记录卡片 ----------

function renderRecordCard(b) {
  return h("div", { class: "record-card" },
    h("div", { class: "record-title" }, `📌 已记录 · ${fmtDate(b.created_at).slice(5)}`),
    b.results.length
      ? b.results.map((g) => h("button", { class: "record-item", onclick: () => openGapFromRecord(g) }, describeResult(g)))
      : h("div", { class: "muted" }, "这次没有提炼出 GAP"),
    b.undoable && h("button", { class: "ghost small-link", onclick: () => undoRecord(b) }, "撤销本次记录"));
}

function openGapFromRecord(g) {
  $("#gap-search").value = g.unit;
  $("#gap-status").value = "";
  gapState.open.add(g.gap_id);
  showTab("gaps");
}

async function undoRecord(b) {
  if (!confirm("撤销本次记录？\n\n本次新增的 GAP 会删除，被本次升级的恢复原状；这段消息变回“未记录”，可以继续聊完再记。")) return;
  try {
    await api(`/api/record-batches/${b.id}/undo`, { method: "POST" });
  } catch (err) {
    return toast(err.message, 4000);
  }
  toast("已撤销本次记录");
  await openConversation(state.convId);
}

// ---------- 登录 ----------

async function logout(allDevices) {
  const ok = await chooseDialog(allDevices
    ? "退出所有设备？\n\n所有手机、电脑上的登录都会失效，包括这一台，大家都要重新输入访问密码。"
    : "退出登录？", [{ label: allDevices ? "全部退出" : "退出", value: true, class: "btn-danger" }, { label: "取消", value: null }]);
  if (!ok) return;
  await api(`/api/logout${allDevices ? "?all_devices=true" : ""}`, { method: "POST" }).catch(() => null);
  location.href = "/login";
}
$("#logout-btn").addEventListener("click", () => logout(false));
$("#logout-all-btn").addEventListener("click", () => logout(true));

// ---------- 启动 ----------

(async function init() {
  state.status = await api("/api/status");
  $("#mock-banner").classList.toggle("hidden", !state.status.mock);
  $("#account-box").classList.toggle("hidden", !state.status.auth);
  showPage("chat");
  newConversation(); // 打开就是一个新对话，像 ChatGPT 一样
  loadConversations();
  refreshOverview();
})();
