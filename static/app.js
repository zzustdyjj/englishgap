// Personal English Agent 前端：原生 JS，无构建步骤。

const $ = (sel) => document.querySelector(sel);

// 创建元素：h("div", {class: "x", onclick: fn}, "文字", child...)
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) {
      el.addEventListener(k.slice(2), v);
      if (k === "onclick" && tag === "li") el.dataset.tap = "";
    }
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

async function api(path, options = {}) {
  return window.SaturnTransport.request(path, options);
}
const jsonBody = (method, body) => ({ method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

let toastTimer;
// 提示：顶部一粒小胶囊，淡入；到时间先淡出再收起
function toast(text, ms = 2500) {
  const el = $("#toast");
  el.textContent = text;
  el.classList.remove("hidden", "leaving");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.classList.add("leaving"); toastTimer = setTimeout(() => el.classList.add("hidden"), 220); }, ms);
}

const fmtDate = (iso) => iso.slice(0, 16).replace("T", " ");
// 对话列表按内容显示图标：有截图 📷、有录音 🎙、附了资料 📚，都没有就是 💬
const convIcons = (c) => [c.has_image && "📷", c.has_audio && "🎙", c.has_material && "📚"].filter(Boolean).join("") || "💬";

// mode：voice 首页（Iris，说话）| chat 打字页。两边是同一个会话：今天的会话（凌晨 4 点为界，见 /api/today）
// awake：Iris 醒着（点过她、还没结束或睡着）；captions：显示字幕（默认不显示，练听力）
const state = { convId: null, mode: "voice", image: null, status: {}, sending: false, materialId: null,
  title: null, day: null, awake: false, captions: false, organizing: false };

// ---------- 页面与侧边栏 ----------

// 首页是 Iris；打字页、GAP 库、资料、库状态、历史、设置从侧边栏或首页按钮打开
const PAGES = {
  home: { title: null, load: () => {} },
  chat: { title: null, load: (messageId) => renderToday(messageId) },
  gaps: { title: "GAP 库", load: () => loadGaps() },
  materials: { title: "资料", load: () => loadMaterials() },
  library: { title: "库状态", load: () => loadLibrary() },
  history: { title: "历史", load: messageId => { if (messageId == null) loadHistory(); } },
  settings: { title: "设置", load: () => loadSettings() },
  export: { title: "导出", load: () => loadExportTab() },
  review: { title: "复习", load: () => loadReview() },
  graph: { title: "图谱", load: () => openGraph() },
  "grouped-review": { title: "复习", load: () => window.GroupedReview.load() },
};
let currentPage = null, navigationEpoch = 0;
let exitArmedAt = null;

const MENU_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>';
const MENU_BACK_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>';
function showPage(name, { messageId = null } = {}) {
  requestAnimationFrame(() => requestAnimationFrame(syncTopbar));  // 换了页面，顶栏按新页面的滚动位置显示
  if (currentPage === "gaps" && name !== "gaps") gapBranchFilter = null;
  if (currentPage === "graph" && name !== "graph") { closeGraph(); graphUnmount(); }
  if (currentPage === "listen" && name !== "listen") window.ListenLab?.leave(); // 听力：离开就停
  closeMessageTools();
  window.MessageActions?.close();
  resetSubNavigation();
  navigationEpoch++;
  if (name !== "home") closePlusMenu();
  exitArmedAt = null;
  if (currentPage === "home" && name !== "home") closeVoiceScreen();
  closeSheet();
  if (name !== "materials" && typeof mat !== "undefined") mat.from = null;
  currentPage = name;
  state.mode = name === "home" ? "voice" : "chat";
  document.querySelectorAll(".page").forEach((s) => s.classList.toggle("hidden", s.id !== `page-${name}`));
  document.querySelectorAll(".nav-item[data-page], .nav-gear[data-page]").forEach((b) => b.classList.toggle("active", b.dataset.page === name));
  document.body.classList.toggle("on-chat", name === "chat");
  document.body.classList.toggle("on-home", name === "home");
  $("#home").classList.toggle("hidden", name !== "home");
  Iris.show(name === "home");
  if (name !== "chat") toggleAttachMenu(false);
  if (name === "home") enterHome();
  setTopbar();
  closeDrawerOnNarrow();
  window.scrollTo(0, 0);
  window.Listen?.place(); // 精听进度条：首页贴在上方，打字页贴在顶栏下
  PAGES[name].load(messageId);
}
// materials.js / templates.js 里还用旧名字
const showTab = (name) => showPage(name === "learn" ? "chat" : name);

// 顶栏：左边 ☰，中间是页面名；打字页右边是“回到 Iris”
function setTopbar() {
  const sub = subLevel(); // 页面里的下一层：左上角变成返回，标题是这一层的名字
  $("#top-title").textContent = sub ? sub.title : currentPage === "chat" ? (state.title || "今天")
    : currentPage === "history" && state.dayTitle ? state.dayTitle : PAGES[currentPage]?.title || "Iris";
  $("#top-title").classList.toggle("renamable", currentPage === "chat" && !sub);
  $("#top-title").title = currentPage === "chat" && !sub ? "点一下改名" : "";
  $("#menu-btn").innerHTML = sub ? MENU_BACK_ICON : MENU_ICON;
  $("#menu-btn").setAttribute("aria-label", sub ? "返回" : "菜单");
  $("#menu-btn").classList.toggle("back", !!sub);
  const actions = [];
  if (sub) actions.push(sub.action);
  if (currentPage === "grouped-review" && !sub) actions.push(h("span", { id: "rv-top-count", class: "rv-top-count", "aria-label": "今天的进度" }));
  if (currentPage === "chat") {
    actions.push(h("button", { class: "ghost top-btn", title: "回到 Iris，用说的", onclick: () => showPage("home") }, "◉ Iris"));
  }
  $("#top-actions").replaceChildren(...actions.filter(Boolean));
}

$("#top-title").addEventListener("click", () => {
  if (currentPage === "chat" && !subLevel() && state.convId != null) renameSession(state.convId, state.title);
});

// 顶栏：内容滚到它下面时才显出毛玻璃和下沿的渐隐（见 style.css 的 page-scrolled）
const syncTopbar = () => document.body.classList.toggle("page-scrolled", (document.scrollingElement?.scrollTop || 0) > 4);
addEventListener("scroll", syncTopbar, { passive: true });
syncTopbar();
const isWide = () => matchMedia("(min-width: 900px)").matches;
// 输入法弹起时（输入框有焦点、键盘在屏幕上）：左边缘划动不拉功能栏；点 ☰ 打开时先收起输入法。
// 只是焦点还在输入框、键盘已经收起，照样能划。键盘高度：安卓 App 写在 <html> 的 --kb 上，网页版看可视区域被顶矮了多少
function keyboardUp() {
  const native = parseFloat(document.documentElement.style.getPropertyValue("--kb")) || 0;
  if (native > 0) return true;
  const view = window.visualViewport;
  return !!view && view.scale === 1 && innerHeight - view.height - view.offsetTop > 100;
}
const typing = () => keyboardUp() && !!document.activeElement?.matches('input:not([type=checkbox],[type=radio],[type=range]), textarea, [contenteditable="true"]');
// Capacitor 把 IME 盖在文档上方，浏览器自己的 focus 滚动不知道这块区域。
function keepFormFieldVisible() {
  const kb = parseFloat(document.documentElement.style.getPropertyValue("--kb")) || 0;
  const field = document.activeElement;
  if (!kb || !field?.matches(":is(#page-materials, #page-settings) :is(input, textarea)")) return;
  const rect = field.getBoundingClientRect();
  const bottom = document.documentElement.clientHeight - kb - 8;
  const top = $("#topbar").getBoundingClientRect().bottom + 8;
  if (rect.bottom > bottom) window.scrollBy({ top: rect.bottom - bottom, behavior: "instant" });
  else if (rect.top < top) window.scrollBy({ top: rect.top - top, behavior: "instant" });
}
document.addEventListener("focusin", keepFormFieldVisible);
addEventListener("resize", keepFormFieldVisible);
new MutationObserver(keepFormFieldVisible).observe(document.documentElement, { attributes: true, attributeFilter: ["style"] });
function toggleDrawer() {
  if (!isWide() && !document.body.classList.contains("drawer-open") && typing()) document.activeElement.blur();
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
$("#menu-btn").addEventListener("click", () => (subLevel() ? returnFromSubpage() : toggleDrawer()));
$("#drawer-backdrop").addEventListener("click", () => document.body.classList.remove("drawer-open"));
document.querySelectorAll(".nav-item[data-page], .nav-gear[data-page]").forEach((b) => b.addEventListener("click", () => showPage(b.dataset.page)));
try { if (localStorage.getItem("drawerCollapsed") === "1") document.body.classList.add("drawer-collapsed"); } catch {}

const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const todayKey = () => ymd(new Date(Date.now() - 4 * 3600 * 1000)); // 凌晨 4 点前算前一天
const studyCalendar = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
});
function shanghaiStudyDay() {
  const parts = Object.fromEntries(studyCalendar.formatToParts(new Date(Date.now() - 4 * 3600e3)).map(p => [p.type, p.value]));
  return [parts.year, parts.month, parts.day].join("-");
}

// 简单的选择对话框：返回点中的按钮的 value，点遮罩或按 Esc 返回 null
function chooseDialog(message, buttons, { title } = {}) {
  return new Promise((resolve) => {
    const close = (value) => {
      overlay.remove();
      document.removeEventListener("keydown", onKey);
      resolve(value);
    };
    const onKey = (e) => e.key === "Escape" && close(null);
    const overlay = h("div", { class: "dialog-overlay", onclick: (e) => e.target === overlay && close(null) },
      h("div", { class: "dialog card", role: title ? "dialog" : null,
        "aria-modal": title ? "true" : null, "aria-label": title },
        title && h("h2", { class: "dialog-title" }, title),
        message instanceof Node ? message : h("p", {}, message),
        h("div", { class: "dialog-actions" }, ...buttons.map((b) =>
          h("button", { type: "button", class: b.class || null, onclick: () => close(b.value) }, b.label)))));
    document.addEventListener("keydown", onKey);
    document.body.append(overlay);
    if (title) overlay.querySelector("button")?.focus({ preventScroll: true });
  });
}

// ---------- 今天的会话 ----------

// 打开 app 就接上现在的会话：今天自己点开 / 新建的那个，或今天最近说过话的那个；过了凌晨 4 点回到新的一天
const PREVIEW_NEW_DAY = new URLSearchParams(location.search).has("newday");
const sessionKey = () => `saturn-session:${state.status?.account_id || "local"}`;
function chosenSession() {
  try {
    const v = JSON.parse(localStorage.getItem(sessionKey()) || "null");
    return v && v.day === todayKey() ? v.id : null;
  } catch { return null; }
}
function chooseSession(id) {
  try { localStorage.setItem(sessionKey(), JSON.stringify({ id, day: todayKey() })); } catch {}
}
async function loadToday() {
  const prefer = chosenSession();
  const conv = await api(`/api/today${prefer != null ? `?prefer=${prefer}` : ""}`);
  if (PREVIEW_NEW_DAY) conv.messages = [];
  state.convId = conv.id;
  state.title = conv.title;
  state.day = conv.day;
  state.loadedDay = todayKey();
  setLatestMaterial(conv.materials.at(-1)?.id ?? null);
  seedIris(conv.messages);
  renderStream(conv.messages);
  window.Listen?.restore(conv); // 今天在精听的视频：进度条接着显示
  // 首页只管聊天：不再在雾里漂以前的 GAP。今天还没聊过（每天第一次打开）：屏幕正中一句问候
  Iris.recall([]);
  showGreeting(!conv.messages.some((m) => m.role === "user" || m.role === "assistant"));
  return conv;
}

// 问候：按时段和周末换着说，同一天里固定一句；不读历史
const GREETINGS = {
  morning: ["早上好，今天有什么安排？", "早，今天打算忙点什么？", "早上好，昨晚睡得好吗？"],
  weekendMorning: ["周末早上好，今天有什么打算？", "早，周末准备怎么过？"],
  noon: ["中午好，吃过饭了吗？", "中午好，午饭吃的什么？"],
  afternoon: ["下午好，在忙什么呢？", "下午好，今天过得怎么样？"],
  weekendAfternoon: ["周末下午，在做什么呢？", "下午好，周末过得怎么样？"],
  evening: ["晚上好，今天过得怎么样？", "晚上好，想聊点什么？", "今天有什么想说说的吗？"],
  late: ["这么晚还没睡？想聊点什么？", "夜深了，想聊点什么？"],
};
function greetingText(now = new Date()) {
  const hour = now.getHours(), weekend = [0, 6].includes(now.getDay());
  const slot = hour >= 5 && hour < 11 ? (weekend ? "weekendMorning" : "morning") : hour < 13 && hour >= 11 ? "noon"
    : hour >= 13 && hour < 18 ? (weekend ? "weekendAfternoon" : "afternoon") : hour >= 18 && hour < 23 ? "evening" : "late";
  const pool = GREETINGS[slot];
  const seed = [...todayKey()].reduce((sum, ch) => sum + ch.charCodeAt(0), 0);
  return pool[seed % pool.length];
}
// 2026-11-28 重做对话：Iris 不主动开口（每天的问候、欢迎回来、首页飘着的 GAP 都先下线）
const IRIS_OPENERS = false;
function showGreeting(on) {
  const el = $("#home-greeting");
  if (!el) return;
  if (!IRIS_OPENERS) on = false;
  if (on && !el.hidden) return;
  el.hidden = !on;
  if (on) el.textContent = greetingText();
}

async function ensureConversation() {
  if (state.convId == null || (state.loadedDay && state.loadedDay !== todayKey())) await loadToday();
  return state.convId;
}

// 切到某个会话接着聊（历史里点开的、新建的）
async function switchSession(id, page = "home") {
  if (state.sending) return toast("Iris 还在回答");
  cancelDictation();
  if (state.awake) sleepIris();
  chooseSession(id);
  $("#vs-captions")?.replaceChildren();
  await loadToday();
  drawerHist.rendered = null;
  loadDrawerHistory();
  showPage(page);
}

async function newSession() {
  const conv = await api("/api/sessions", jsonBody("POST", {})).catch((err) => toast(err.message, 4000));
  if (!conv) return;
  document.body.classList.remove("drawer-open");
  await switchSession(conv.id);
  toast("新的对话");
}

// 改名：弹一个输入框
async function renameSession(id, current) {
  const input = h("input", { type: "text", class: "rename-input", value: current || "", maxlength: "60", placeholder: "给这段对话起个名字" });
  setTimeout(() => { input.focus(); input.select(); }, 30);
  input.addEventListener("keydown", (e) => e.key === "Enter" && input.closest(".dialog")?.querySelector("button.primary")?.click());
  const ok = await chooseDialog(input, [{ label: "保存", value: true, class: "primary" }, { label: "取消", value: null }], { title: "改名" });
  const title = input.value.trim();
  if (!ok || !title || title === current) return;
  const res = await api(`/api/conversations/${id}`, jsonBody("PATCH", { title })).catch((err) => toast(err.message, 4000));
  if (!res) return;
  if (id === state.convId) { state.title = res.title; setTopbar(); }
  drawerHist.rendered = null;
  loadDrawerHistory();
  if (currentPage === "history") loadHistory();
}

// 沉睡时漂在雾里的：最近三天整理的 GAP 摘要；点一下，Iris 醒来寒暄一句就问它
async function loadRecall() {
  if (!IRIS_OPENERS) return;
  const items = await api("/api/home/recall").catch(() => null);
  if (items && !state.awake && !hf.on) Iris.recall(items);
}

async function recallAsk(item) {
  await wakeIris();
  if (state.awake) startDiscussion(item.gap_id);
}

// Iris 醒着时液体里流着今天说过的词；说错过的带微光
function seedIris(messages) {
  const mine = messages.filter((m) => m.role === "user" && m.text);
  const words = mine.flatMap((m) => Iris.contentWords(m.text));
  const errors = mine.flatMap((m) => (m.correction?.edits || []).filter((e) => e.type === "error").map((e) => e.original));
  Iris.seed(words, errors);
}

// 打字页：今天的会话，所有消息（包括语音说的）
async function renderToday(messageId) {
  const epoch = navigationEpoch;
  const conv = await api(`/api/conversations/${await ensureConversation()}`).catch((err) => toast(err.message, 4000));
  if (!conv || epoch !== navigationEpoch) return;
  state.title = conv.title;
  setTopbar();
  const messages = $("#messages");
  messages.replaceChildren(...conv.messages.map((m) => buildMessage(m, { spoken: m.role === "assistant" && !!m.audio_url })));
  if (!conv.messages.some((m) => m.role !== "material")) {
    messages.append(h("div", { class: "empty" }, "这段对话还没开始。打字、发截图、引用资料都行；点右上角「◉ Iris」回去直接说。"));
  }
  watchMaterialChips();
  updateActionBtn();
  // Let the reader observe the new message list before setting the initial position.
  if (messageId != null) queueMicrotask(() => {
    if (epoch === navigationEpoch) messageReader.reset(findConversationSource(messages, messageId));
  });
  else if (chatReturnY != null) { const y = chatReturnY; chatReturnY = null; messageReader.restore(Math.min(y, document.scrollingElement.scrollHeight - innerHeight)); }
  else messageReader.reset();
}
let chatReturnY = null; // 从资料详情等下一层返回对话：回到离开时的位置

function findConversationSource(messages, messageId) {
  if (messageId == null) return null;
  const id = CSS.escape(String(messageId));
  const target = messages.querySelector(`[data-message-id="${id}"], [data-msg-id="${id}"]`);
  if (target) target.classList.add("gap-source-message");
  else toast("原消息已不可用，已打开原对话");
  return target;
}

function setLatestMaterial(id) {
  state.materialId = id;
}

// 历史页按天显示，没有单独的对话列表了
function loadConversations() {
  if (currentPage === "history") loadHistory();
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
  }, h("button", { class: "chip", disabled: mat.id ? null : "",
    onclick: () => mat.id && (mat.mode === "listen" ? Listen.open(mat.id) : openMaterial(mat.id)) },
    `${mat.mode === "listen" ? "🎧 精听" : "📚 附上了资料"}《${mat.title}》${mat.mode === "discuss" ? " · 陪我聊" : ""}`,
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

// 把资料用进今天的会话：“我来问”挂上就行；“陪我聊”让 Iris 先开口
async function useMaterial(id, title, mode) {
  let msg;
  try {
    const convId = await ensureConversation();
    msg = await api(`/api/conversations/${convId}/materials`, jsonBody("POST", { material_id: id, mode }));
  } catch (err) {
    return toast(err.message, 4000);
  }
  if (!document.querySelector(`#messages [data-msg-id="${msg.id}"]`)) {
    $("#messages").append(buildMaterialChip(msg));
    if (currentPage === "chat") scrollToBottom();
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
  spoken=spoken || (!!state.status.unified_audio&&m.role==='assistant'&&!!m.audio_url);
  if (m.role === "material") return buildMaterialChip(m);
  const el = h("div", { class: `msg ${m.role}${m.recorded ? " recorded" : ""}`,
    "data-message-id": m.id || null, "data-message-revision": m.revision || 0, "data-role": m.role, "data-raw": m.text || "", "data-audio-url": m.audio_url || "" },
    ...(m.image_urls?.length ? m.image_urls : m.image_url ? [m.image_url] : []).map((u) => h("img", { src: u, alt: "截图" })),
    m.audio_url && !spoken && h("audio", { src: m.audio_url, controls: "", preload: "none" }),
    m.role === "user" && materialChips(m.materials));
  if (spoken) {
    renderSpokenReply(m, el);
  } else if (m.role === "assistant") {
    el.append(h("div", { class: "md" }, ...renderReply(replyDisplayText(m.text, m.markers))));

  } else if (m.text) {
    el.append(h("span", { class: "user-text" }, ...renderCorrected(m.text, m.correction)));
  }
  el.markers = m.markers || [];
  el.append(gapChipRow(m.markers));
  return el;
}

// 指令本身也是有效回复；听力题不必带引导语，更不能拿答案填补空白。
function replyDisplayText(text, markers = []) {
  return text?.trim() ? text : markers.some((mk) => mk.kind === "play") ? "听完后，说说你听到了什么。" : "";
}

// 放过的原声留一个重播入口（点一下回答，在下面那排按钮里）；资料片段需要打开进度条，GAP 原声独立播放。
function clipsOf(markers) {
  const seen = new Set();
  return (markers || []).filter((mk) => {
    if (mk.kind === "clip") return true;
    if (mk.kind !== "play" || seen.has(mk.gap_id)) return false;
    seen.add(mk.gap_id);
    return true;
  });
}
const clipTime = (mk) => `${Math.floor(mk.start / 60)}:${String(Math.floor(mk.start % 60)).padStart(2, "0")}`;
const clipLabel = (mk) => mk.kind === "play" ? "原声" : `${mk.rate < 1 ? "慢放" : "原声"} ${clipTime(mk)}`;
async function playClip(mk) {
      if (mk.kind === "play") {
        unlockAudio();
        stopPlayback();
        const turn = ++speech.turn;
        await playGapAudio(mk.gap_id, turn, mk.ordered === true);
        await playbackIdle();
        if (hf.on && turn === speech.turn && (hf.state === "waiting" || hf.state === "speaking")) hfListen();
        return;
      }
      if (!Listen.audioUrl()) return toast("先打开这个视频的进度条");
      unlockAudio();
      stopPlayback();
      enqueueSpeech({ url: Listen.audioUrl(), start: mk.start, end: mk.end, rate: mk.rate }, ++speech.turn);
}

// ---------- 对话：标在用户原句上的改正 ----------

// 错误：红线划掉、补上正确的；不地道：蓝色波浪线，后面给出地道说法；语音里说的中文：划掉，换成英文
function renderCorrected(text, correction) {
  const edits = (correction?.edits || []).filter((e) => e.type !== "zh"); // 中文不算错，不划掉
  const en = englishOf(text, correction);
  if (!edits.length) return [text, ...en];
  const out = [];
  let pos = 0;
  for (const e of edits) {
    if (e.start < pos) continue;
    out.push(text.slice(pos, e.start), renderFix(e));
    pos = e.end;
  }
  out.push(text.slice(pos));
  return [...out.filter((x) => x !== ""), ...en];
}

// 这条消息的英文版：消息里有中文（纯中文、中英夹杂）才显示在消息下面；纯英文只在原句上标改正。「练这句」和播放都用它
function englishOf(text, correction) {
  const english = correction?.english;
  if (!english) return [];
  return [h("span", { class: "practice-en", hidden: "", "data-en": english }),
    ...(/[㐀-鿿]/.test(text) ? [h("span", { class: "user-en", lang: "en" }, english)] : [])];
}
// 以前的消息还没有英文版：滑到眼前时补一次
const englishFill = { tried: new Set(), queue: [], busy: 0, io: null, timer: 0 };
function fillEnglishLater() {
  clearTimeout(englishFill.timer);
  englishFill.timer = setTimeout(() => {
    englishFill.io ||= new IntersectionObserver((entries) => entries.forEach((e) => {
      if (!e.isIntersecting) return;
      englishFill.io.unobserve(e.target);
      englishFill.queue.push(e.target);
      pumpEnglishFill();
    }));
    for (const line of document.querySelectorAll('[data-role="user"][data-message-id], .vs-line.you[data-message-id]')) {
      const id = +line.dataset.messageId;
      if (!id || englishFill.tried.has(id) || line.querySelector(".practice-en") || !/[A-Za-z㐀-鿿]/.test(line.dataset.raw || "")) continue;
      englishFill.tried.add(id);
      englishFill.io.observe(line);
    }
  }, 400);
}
async function pumpEnglishFill() {
  while (englishFill.busy < 2 && englishFill.queue.length) {
    const line = englishFill.queue.shift();
    englishFill.busy++;
    try {
      const id = line.dataset.messageId, raw = line.dataset.raw || "";
      const res = await fetch(`/api/messages/${id}/english`, jsonBody("POST", {}));
      const correction = res.ok ? (await res.json()).correction : null;
      if (correction?.english) {
        for (const el of document.querySelectorAll(`[data-message-id="${id}"]`)) {
          if (el.dataset.raw !== raw || el.querySelector(".practice-en")) continue;
          const span = el.querySelector(".user-text") || [...el.children].reverse().find((c) => c.tagName === "SPAN");
          span?.append(...englishOf(raw, correction));
        }
      }
    } catch {}
    englishFill.busy--;
  }
}
new MutationObserver(fillEnglishLater).observe(document.documentElement, { childList: true, subtree: true });

function renderFix(e) {
  if (e.type === "style") {
    return h("span", { class: "fix fix-style", title: "更地道的说法" },
      h("span", { class: "fix-orig" }, e.original), h("span", { class: "fix-note" }, ` → ${e.replacement}`));
  }
  if (e.type === "zh") {
    return h("span", { class: "fix fix-zh", title: "换成英文" }, h("del", {}, e.original), " ", h("ins", {}, e.replacement));
  }
  const parts = [];
  wordDiff(e.original, e.replacement).forEach(([op, word], i) => {
    if (i) parts.push(" ");
    parts.push(op === "del" ? h("del", {}, word) : op === "ins" ? h("ins", {}, word) : word);
  });
  return h("span", { class: "fix fix-error" }, ...parts);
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

function appendMessage(m, { autoplay = false, spoken = false } = {}) {
  const el = buildMessage(m, { spoken });
  $("#messages").append(el);
  if (autoplay && m.role === "assistant") {
    if (m.audio_url) playAudio(m.audio_url);
    else speak(stripMarkdown(m.text));
  }
  return el;
}
const scrollToBottom = () => { if (currentPage === 'chat') messageReader.follow(); };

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
async function submitComposer(audio = null) {
  const text = $("#text-input").value.trim();
  if (!text && !state.image && !audio) return;
  if (!audio && !state.image && text.length < 400 && VIDEO_LINK.test(text)) {
    $("#text-input").value = ""; // 贴了视频链接：做成精听资料，进度条浮出来
    return Listen.fromText(text);
  }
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
  btn.title = state.sending ? "Iris 正在回答" : send ? "发送" : "回到 Iris";
}
$("#action-btn").addEventListener("click", () => {
  if (state.sending) return;
  if (composerHasContent()) $("#composer").requestSubmit();
  else showPage("home");
});

// 语音输入：点一下开始说，再点一下发送。AI 听原声回答，照常用文字回复
$("#composer-mic").addEventListener("click", async () => {
  if (state.sending && !recorder.ctx) return toast("Iris 还在回答");
  const wav = await toggleRecording($("#composer-mic"), "🎙", "", true);
  if (wav) submitComposer(wav);
});

// ---------- 语音：录音（16kHz 单声道 WAV） ----------

const recorder = { stream: null, ctx: null, node: null, chunks: [], startedAt: 0, timer: null };

async function startRecording(onFrame = null, capture = recorder) {
  if (!navigator.mediaDevices?.getUserMedia) {
    toast("当前页面不能使用麦克风：请通过 https 网址（tunnel.bat 生成的地址）或本机 127.0.0.1 打开。", 6000);
    return false;
  }
  try {
    capture.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch {
    toast("没有拿到麦克风权限，请在浏览器设置里允许。", 5000);
    return false;
  }
  capture.ctx = new (window.AudioContext || window.webkitAudioContext)();
  const source = capture.ctx.createMediaStreamSource(capture.stream);
  capture.node = capture.ctx.createScriptProcessor(4096, 1, 1);
  capture.chunks = [];
  capture.onFrame = onFrame;
  capture.node.onaudioprocess = (e) => {
    const data = new Float32Array(e.inputBuffer.getChannelData(0));
    if (capture.onFrame) capture.onFrame(data);
    else capture.chunks.push(data);
  };
  source.connect(capture.node);
  capture.node.connect(capture.ctx.destination);
  capture.startedAt = Date.now();
  return true;
}

// 停止录音；keep=true 时返回 WAV Blob
function stopRecording(keep = true, capture = recorder) {
  if (!capture.ctx) return null;
  capture.node?.disconnect();
  capture.stream.getTracks().forEach((t) => t.stop());
  const rate = capture.ctx.sampleRate;
  capture.ctx.close();
  capture.ctx = null;
  clearInterval(capture.timer);
  if (capture.btn) {
    capture.btn.classList.remove("recording");
    capture.btn.textContent = capture.idleLabel;
    capture.btn = null;
    updateActionBtn();
  }
  if (!keep) return null;
  const length = capture.chunks.reduce((n, c) => n + c.length, 0);
  const samples = new Float32Array(length);
  let offset = 0;
  for (const c of capture.chunks) { samples.set(c, offset); offset += c.length; }
  const out = downsample(samples, rate, 16000);
  capture.level = speechLevel(out, 16000);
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
  player.play().catch(() => toast("点 ▶ 收听"));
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
    toast("太短了，再说一次", 2000);
    return null;
  }
  if (recorder.level.peak === 0) {
    toast("麦克风没有声音", 3000);
    return null;
  }
  if (recorder.level.speech < 0.2) {
    toast("没听清，再说一次", 2200);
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
    pcm.analyser = pcm.ctx.createAnalyser();
    pcm.analyser.fftSize = 512;
    pcm.analyser.connect(pcm.ctx.destination);
  }
  if (pcm.ctx.state === "suspended") pcm.ctx.resume().catch(() => {});
  return pcm.ctx;
}

function playPcm(b64, rate, turn, tutorIndex = null) {
  if (turn <= speech.muted || turn !== speech.turn) return;
  const item = {pcmData:b64, rate, turn, tutorIndex};
  const tail = speech.queue.findIndex(x => x.afterStream);
  if (tail < 0) speech.queue.push(item);
  else speech.queue.splice(tail, 0, item);
  pumpSpeech();
}

function schedulePcm(b64, rate, turn, tutorIndex = null) {
  if (turn <= speech.muted || turn !== speech.turn) return;
  if (speech.playing) {
    speech.queue.push({pcmData:b64,rate,turn,tutorIndex});
    return;
  }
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
  src.connect(pcm.analyser || ctx.destination);
  const at = Math.max(ctx.currentTime + 0.05, pcm.next);
  if(tutorIndex!==null && liveAudioTracker){
    const offset=liveAudioOffsets.get(tutorIndex)||0;
    liveAudioTracker.chunk(tutorIndex,at,buffer.duration,offset);
    liveAudioOffsets.set(tutorIndex,offset+buffer.duration*1000);
  }
  src.start(at);
  src.voiceStart=at;src.voiceEnd=at+buffer.duration;
  if(!pcm.audibleAt)pcm.audibleAt={at,turn};
  pcm.next = at + buffer.duration;
  pcm.sources.add(src);
  src.onended = () => {
    pcm.sources.delete(src);
    checkIdle();
  };
  hfSetState("speaking");
}

const isIdle = () => !speech.playing && !speech.queue.length && !pcm.sources.size && !pcm.streaming;
// Iris 正在说的音量（服务器合成的语音才有；设备自带朗读时 Iris 按节奏自己动）
const pcmBuf = new Float32Array(512);
function pcmLevel() {
  if (!pcm.analyser || !pcm.sources.size) return 0;
  pcm.analyser.getFloatTimeDomainData(pcmBuf);
  return Math.min(1, Math.sqrt(pcmBuf.reduce((s, x) => s + x * x, 0) / pcmBuf.length) * 5);
}
function checkIdle() {
  pumpSpeech();
  if (isIdle()) {
    liveMetric('audio_ended',speech.turn);
    speech.idleWaiters.splice(0).forEach((resolve) => resolve());
  }
}

function speakNow(text, rate, onend) {
  if (!("speechSynthesis" in window)) return onend?.();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = /[一-鿿]/.test(text) ? "zh-CN" : "en-US";
  u.rate = rate;
  // 有些浏览器读完不触发 onend：按文字长度估一个时间兜底，免得队列卡住
  let finished = false;
  const finish = () => { if (!finished) { finished = true; clearTimeout(timer); onend?.(); } };
  const fallback = () => {
    if (speechSynthesis.paused || speechSynthesis.speaking) timer = setTimeout(fallback, 1000);
    else finish();
  };
  let timer = setTimeout(fallback, 2000 + (text.length * 90) / rate);
  u.onend = u.onerror = finish;
  speechSynthesis.speak(u);
}

function enqueueSpeech(item, turn) {
  if (turn <= speech.muted || turn !== speech.turn) return; // 旧轮次不能重新抢占播放器
  item.turn = turn;
  item.afterStream = !!item.resume || (item.ordered !== true && !!(item.url || item.pending || item.closeListen));
  const resumeAt = speech.queue.findIndex(x => x.resume);
  if (!item.resume && resumeAt >= 0) speech.queue.splice(resumeAt, 0, item);
  else speech.queue.push(item);
  pumpSpeech();
}

function pumpSpeech() {
  if (speech.playing) return;
  while (speech.queue.length) {
    const first = speech.queue[0];
    if (first.turn <= speech.muted || first.turn !== speech.turn || first.skip) { speech.queue.shift(); first.cancel?.(); continue; }
    if (first.pcmData != null) {
      speech.queue.shift(); schedulePcm(first.pcmData,first.rate,first.turn,first.tutorIndex); continue;
    }
    if (first.pending || pcm.sources.size || (first.afterStream && pcm.streaming)) return;
    break;
  }
  const item = speech.queue.shift();
  if (!item) {
    if (isIdle()) speech.idleWaiters.splice(0).forEach(resolve => resolve());
    return;
  }
  if (item.resume || item.closeListen) {
    item.resume ? Listen.resume() : Listen.close(true);
    return pumpSpeech();
  }
  speech.playing = true;
  hfSetState("speaking");
  let settled=false;
  const next = (ok = true) => {
    if (settled || !speech.playing || item.turn <= speech.muted || item.turn !== speech.turn) return;
    settled=true;
    speech.cleanup?.();speech.cleanup=null;
    speech.playing = false;
    item.finish?.(ok);
    pumpSpeech();
  };
  if (item.start != null) { // 一段原声：从 start 放到 end，慢放时 rate < 1
    let timer;
    const stop = () => {
      if(settled || item.turn!==speech.turn || item.turn<=speech.muted)return;
      clearTimeout(timer);player.ontimeupdate=player.onerror=null;player.pause();next();
    };
    const go = () => {
      if(settled || item.turn!==speech.turn || item.turn<=speech.muted)return;
      player.currentTime = item.start;
      player.defaultPlaybackRate = player.playbackRate = item.rate || 1;
      player.ontimeupdate = () => player.currentTime >= item.end && stop();
      timer = setTimeout(stop, ((item.end - item.start) / (item.rate || 1)) * 1000 + 1500);
      player.play().catch(stop);
    };
    player.onended = null;
    player.onerror = stop;
    if (!player.src.endsWith(item.url)) {
      player.src = item.url;
      player.addEventListener("loadedmetadata", go, { once: true });
    } else go();
    speech.cleanup=()=>{clearTimeout(timer);player.removeEventListener('loadedmetadata',go);};
  } else if (item.url) {
    player.src = item.url;
    player.preservesPitch = true;
    player.defaultPlaybackRate = player.playbackRate = item.rate || 1;
    player.ontimeupdate = item.progress ? ()=>item.progress(Math.round(player.currentTime*1000)) : null;
    player.onended = ()=>next(true);
    player.onerror = ()=>next(false);
    player.onplaying=()=>liveMetric('first_audio_played',item.turn);
    let lastPosition=0,lastProgress=Date.now();
    const watchdog=setInterval(()=>{
      if(player.currentTime>lastPosition){lastPosition=player.currentTime;lastProgress=Date.now();}
      else if(Date.now()-lastProgress>15000){player.pause();next(false);toast('这段音频暂时播放不了，可以直接继续说',4000);}
    },1000);
    speech.cleanup=()=>{clearInterval(watchdog);player.onplaying=null;};
    player.play().catch(()=>next(false));
  } else {
    if(item.strict){
      if(!('speechSynthesis' in window)){next(false);return;}
      const utterance=new SpeechSynthesisUtterance(item.text);
      utterance.lang=/[一-鿿]/.test(item.text)?'zh-CN':'en-US';utterance.rate=item.rate||1;
      utterance.onend=()=>next(true);utterance.onerror=()=>next(false);
      speechSynthesis.speak(utterance);
    }else speakNow(item.text, item.rate || 1, next);
  }
}

function stopPlayback() {
  liveAudioTracker?.stop();
  tutorPlayer?.cancel();
  for(const owner of liveTurns.values())owner.planActive=false;
  speech.muted = speech.turn;
  speech.queue.forEach(item => item.cancel?.());
  speech.queue = [];
  speech.cleanup?.();speech.cleanup=null;
  speech.playing = false;
  player.onended = player.onerror = player.ontimeupdate = null;
  player.pause();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
  for (const src of pcm.sources) {
    src.onended = null;
    try { src.stop(); } catch {}
  }
  pcm.sources.clear();
  pcm.next = 0;
  pcm.audibleAt=null;
  pcm.streaming = false;
  speech.idleWaiters.splice(0).forEach((resolve) => resolve());
}

// 等这一轮的语音全部播完（或被打断）
const playbackIdle = () => new Promise((resolve) => (isIdle() ? resolve() : speech.idleWaiters.push(resolve)));

// 重播一条 AI 语音回复；rate < 1 为慢速
function replayMessage(m, rate = 1) {
  // 没有原声的回复（不在通话时打字的回答）：用 TTS 朗读
  unlockAudio();
  stopPlayback();
  const turn = ++speech.turn;
  enqueueSpeech(m.audio_url ? {url:m.audio_url,rate} : {text:stripMarkdown(splitExtra(m.text)[0]),rate}, turn);
  return playbackIdle().then(() => resumeAfterReplay(turn));
}
// 读用户消息的英文版：没有原声，服务器用平常的 TTS（qwen-audio-3.1-tts-flash + Bella）现合成（同一句合成过就直接放）；
// 慢速也是服务器按慢语速重新合成的（rate_applied），连读不会被拉散。合成不了才用设备朗读
async function speakEnglish(text, rate = 1) {
  unlockAudio();
  stopPlayback();
  const turn = ++speech.turn;
  let out = null;
  try { out = await api("/api/tts", jsonBody("POST", { text, always: true, rate })); } catch {}
  if (turn !== speech.turn) return;
  const url = out?.audio_url;
  enqueueSpeech(url ? { url, rate: out.rate_applied ? 1 : rate } : { text, rate }, turn);
  return playbackIdle().then(() => resumeAfterReplay(turn));
}
function resumeAfterReplay(turn) {
  if (turn === speech.turn && hf.on && !hf.muted && !hf.focusPaused && !state.sending
      && (hf.state === 'speaking' || hf.state === 'waiting')) hfListen();
}

// ---------- 语音对话：发送一轮 ----------

// “隐藏 AI 文字”只在语音对话里生效；回到打字后语音回复也显示文字
const textHidden = () => state.mode === "voice" && !state.captions;

function renderVoicePending(reply) {
  if (!reply) return [h("span", { class: "muted" }, "AI 正在听你说…")];
  if (textHidden()) return [h("span", { class: "muted" }, "🔊 AI 正在回答…")];
  return [h("div", { class: "md" }, ...renderReply(reply))];
}

async function sendVoice(wav) {
  const turn = ++speech.turn;
  const current = () => turn === speech.turn && turn > speech.muted;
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
  const userEl = appendMessage({ role: "user", text: "", audio_url: URL.createObjectURL(wav) });
  const heard = h("div", { class: "muted" }, "识别中…");
  userEl.append(heard);
  const aiEl = h("div", { class: "msg assistant" }, ...renderVoicePending(""));
  $("#messages").append(aiEl);
  scrollToBottom();
  const refs = hc.callRefs.splice(0); // 通话中挂上的截图：跟这句话一起发
  renderRefs();
  newTurn();
  state.cardTurn = refs.length > 0;
  caption("you", thumbsOf(refs), h("span", { class: "muted" }, "识别中…"));
  captionAi("");
  const homeTurn = $("#vs-ai")?.closest?.(".vs-turn");
  pcm.streaming = state.status.tts === "server";

  const form = new FormData();
  form.append("audio", wav, "speech.wav");
  refs.forEach((f) => form.append("images", f, f.name || "screenshot.jpg"));
  if (Listen.pos() != null) form.append("pos", String(Listen.pos())); // 精听：停在哪
  if (Listen.state()) form.append("listen", Listen.state()); // 视频窗展开 / 收起着
  let reply = "";
  let failed = false;
  let completed = false;
  try {
    const res = await fetch(`/api/conversations/${convId}/voice/stream`, { method: "POST", body: form });
    if (res.status === 401) return (location.href = "/login");
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `请求失败（${res.status}）`);
    }
    await readEvents(res, (ev) => {
      // 输入识别和失败必须收尾到各自气泡；只有当前轮可以播放或改变当前字幕。
      if (ev.type === "error") throw new Error(ev.detail);
      if (!current() && !["done", "transcript"].includes(ev.type)) return;
      if (ev.type === "transcript") {
        heard.textContent = ev.text;
        heard.className = "";
        const line = homeTurn?.querySelector('.vs-line.you');
        if (line) {
          line.replaceChildren(...[thumbsOf(refs), h("span", {}, ev.text)].filter(Boolean));
          line.dataset.raw = ev.text;
        }
        if (current()) Iris.say(ev.text); // 你说的词像墨滴一样落进去
      } else if (ev.type === "correction") {
        heard.replaceChildren(...renderCorrected(ev.text, ev.correction));
        caption("you", thumbsOf(refs), h("span", {}, ...renderCorrected(ev.text, ev.correction)));
        (ev.correction?.edits || []).filter((e) => e.type === "error").forEach((e) => Iris.markError(e.original));
      } else if (ev.type === "marker") {
        handleMarker(ev, turn);
      } else if (ev.type === "sentence") {
        reply += (reply && !/[一-鿿]$/.test(reply) ? " " : "") + ev.text;
        aiEl.replaceChildren(...renderVoicePending(reply));
        captionAi(reply);
        if (state.captions) Iris.rise(ev.text);
        if (state.status.tts !== "server") enqueueSpeech({ text: stripMarkdown(ev.text) }, turn);
        if (nearBottom()) scrollToBottom();
      } else if (ev.type === "extra") { // 拓展段：只显示，不读
        reply += "\n" + ev.text;
        aiEl.replaceChildren(...renderVoicePending(reply));
        captionAi(reply);
      } else if (ev.type === "pcm") {
        playPcm(ev.data, ev.rate, turn);
      } else if (ev.type === "audio_fail") {
        toast("有一句语音没合成出来，可以点“显示文字”看", 4000);
      } else if (ev.type === "done") {
        completed = true;
        userEl.replaceWith(buildMessage(ev.user));
        aiEl.replaceWith(buildMessage(ev.assistant, { spoken: true }));
        finishCaptionTurn(homeTurn, ev.assistant, ev.user);
      } else if (ev.type === "error") {
        throw new Error(ev.detail);
      }
    });
    if (!completed) throw new Error("语音连接中断，回答没有完整接收");
    if (first && current()) {
      refreshTitleLater(convId);
      loadConversations();
    }
  } catch (err) {
    failed = true;
    aiEl.remove();
    if (!reply && isNoSpeech(err)) { // 没人说话：这条语音不留，重说就行；截图放回去
      homeTurn?.remove();
      userEl.remove();
      if (refs.length && state.convId === convId) { hc.callRefs.unshift(...refs); renderRefs(); }
    } else if (!reply) {
      markVoiceFailed(userEl, heard, wav);
      const line = homeTurn?.querySelector('.vs-line.you');
      if (line && !line.dataset.raw) line.replaceChildren(...[thumbsOf(refs), h("span", { class: "muted" }, "（一段语音）")].filter(Boolean));
      failTurn(err, () => { userEl.remove(); if (refs.length) hc.callRefs.unshift(...refs); sendVoice(wav); }, homeTurn?.querySelector('.vs-line.ai') || null);
    } else {
      const line = homeTurn?.querySelector('.vs-line.ai');
      if (line) captionAi(reply, [], {pending:false, target:line});
      if (current()) toast(err instanceof TypeError ? "网络断了，回答没说完" : `回答中断了：${err.message}`, 5000);
    }
  } finally {
    if (turn === speech.turn) {
      setVoiceBusy(false);
      pcm.streaming = false;
      checkIdle();
    }
  }
  if (!failed && current()) await playbackIdle();
  // 用户已经在说下一句（插话）时不要打断录音
  if (hf.on && current() && (hf.state === "waiting" || hf.state === "speaking")) hfListen();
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
async function startDiscussion(gapId = null, { discuss = false } = {}) {
  const convId = state.convId;
  const voiceMode = state.mode === "voice";
  const turn = ++speech.turn;
  const current = () => turn === speech.turn && turn > speech.muted;
  if (voiceMode) {
    newTurn();
    captionAi("");
  }
  const homeTurn = voiceMode ? $("#vs-ai")?.closest?.(".vs-turn") : null;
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
    const res = await fetch(`/api/conversations/${convId}/opener`, gapId || discuss
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ gap_id: gapId, discuss }) }
      : { method: "POST" });
    if (res.status === 401) return (location.href = "/login");
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `请求失败（${res.status}）`);
    }
    await readEvents(res, (ev) => {
      if (!current() && ev.type !== "done") return;
      if (ev.type === "delta") {
        reply += ev.text;
        aiEl.replaceChildren(h("div", { class: "md" }, ...renderReply(reply)));
        if (nearBottom()) scrollToBottom();
      } else if (ev.type === "marker") {
        handleMarker(ev, turn);
      } else if (ev.type === "sentence") {
        reply += (reply && !/[一-鿿]$/.test(reply) ? " " : "") + ev.text;
        aiEl.replaceChildren(...renderVoicePending(reply));
        captionAi(reply);
        if (state.captions) Iris.rise(ev.text);
        if (state.status.tts !== "server") enqueueSpeech({ text: stripMarkdown(ev.text) }, turn);
        if (nearBottom()) scrollToBottom();
      } else if (ev.type === "extra") { // 拓展段：只显示，不读
        reply += "\n" + ev.text;
        aiEl.replaceChildren(...renderVoicePending(reply));
        captionAi(reply);
      } else if (ev.type === "pcm") {
        playPcm(ev.data, ev.rate, turn);
      } else if (ev.type === "audio_fail") {
        toast("有一句语音没合成出来，可以点“显示文字”看", 4000);
      } else if (ev.type === "done") {
        aiEl.replaceWith(buildMessage(ev.assistant, { spoken: voiceMode }));
        if (voiceMode) finishCaptionTurn(homeTurn, ev.assistant);
        loadConversations(); // AI 开了口，这段对话就算数了
      } else if (ev.type === "error") {
        throw new Error(ev.detail);
      }
    });
  } catch (err) {
    if (!current()) return;
    failed = true;
    aiEl.remove();
    toast(`AI 没能开口：${err instanceof TypeError ? "网络连接失败" : err.message}。可以直接先说一句`, 5000);
  } finally {
    if (voiceMode) {
      if (turn === speech.turn) {
        setVoiceBusy(false);
        pcm.streaming = false;
        checkIdle();
      }
    }
  }
  if (voiceMode && !failed && current()) {
    await playbackIdle();
    if (hf.on && current() && (hf.state === "waiting" || hf.state === "speaking")) hfListen();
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
  updateActionBtn();
  voiceVisual();
}

// ===== 底光：通话、听写的状态都画在屏幕底部的一层光里（#dock-glow），不写字 =====
// 接通中：一团光左右慢慢扫；Iris 在说：珊瑚色，跟她的音量；你在说：暖白，跟你的音量；Iris 在想：压低，紫和珊瑚慢慢流动；
// 静音：几乎熄灭；听写：同一种暖白光，更小更低。
// 光本身漂得慢；音量进来时起得快、落得慢，有声和没声一眼能分清。
const dockGlow = { voice: "off", mic: 0, since: 0, note: "", running: false, lvl: 0, talk: 0, w: {}, size: null, colors: null, lastTimer: "" };
const GLOW_MODES = ["connecting", "iris", "you", "think", "muted", "dict", "held", "wait"];
GLOW_MODES.forEach(k => dockGlow.w[k] = 0);
function glowColors() {
  const cs = getComputedStyle(document.documentElement);
  const rgb = (name, fallback) => {
    const v = cs.getPropertyValue(name).trim();
    const m = /^#([0-9a-f]{6})$/i.exec(v);
    return m ? [0, 2, 4].map(i => parseInt(m[1].slice(i, i + 2), 16)).join(",") : fallback;
  };
  const bg = rgb("--iris-bg", "14,12,18").split(",").map(Number);
  const dark = (bg[0] * .3 + bg[1] * .59 + bg[2] * .11) < 128;
  return { dark, iris: rgb("--iris-c2", "255,107,90"), you: dark ? "255,224,208" : "150,108,98", think: dark ? "178,146,255" : "124,96,224" };
}
new MutationObserver(() => { dockGlow.colors = null; }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class"] });
matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => { dockGlow.colors = null; });
new ResizeObserver(() => { dockGlow.size = null; }).observe($("#dock-glow"));

function glowTarget() {
  if (hc.take) return "dict";
  if (hc.callTyping && !["speaking", "processing", "reading", "connecting", "error"].includes(dockGlow.voice)) return "held";
  return { connecting: "connecting", speaking: "iris", capturing: "you", continuing: "wait", waiting: "you", processing: "think", reading: "think", paused: "muted", muted: "muted" }[dockGlow.voice] || "";
}
// 麦克风的 RMS 换成 0–1：底噪以下算没声，正常说话在 0.3–0.9
const micLevel = (rms) => Math.min(1, Math.max(0, (rms - .006) / .07)) ** .7;

function dockTimer() {
  const flash = dockGlow.flash && Date.now() < dockGlow.flash.until ? dockGlow.flash.text : "";
  let time = "";
  if (dockGlow.since) {
    const sec = Math.floor((Date.now() - dockGlow.since) / 1000);
    time = `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
  }
  const word = flash || dockGlow.note || dockGlow.word || "";
  const text = flash || dockGlow.note || [dockGlow.word, time].filter(Boolean).join(" · ");
  if (text === dockGlow.lastTimer) return;
  dockGlow.lastTimer = text;
  const el = $("#home-status");
  el.textContent = text;
  el.toggleAttribute("data-word", !!word);
  el.toggleAttribute("data-flash", !!flash);
  // 换了一个词（不是计时走了一秒）：轻轻淡入
  if (word !== dockGlow.lastWord) { dockGlow.lastWord = word; el.classList.remove("swap"); void el.offsetWidth; el.classList.add("swap"); }
}
// 通话里的一次性消息（没听清、重新连上……）：在底栏中间闪两秒，不弹到顶部；不在通话界面时照常用提示
function callNotice(text, ms = 2200) {
  if (!state.awake || !voiceOpen() || document.body.classList.contains("composing")) return toast(text, ms);
  dockGlow.flash = { text, until: Date.now() + ms };
  dockTimer();
  setTimeout(dockTimer, ms + 30);
}

function wakeGlow() {
  if (dockGlow.running || !voiceOpen()) return;
  dockGlow.running = true;
  let last = performance.now();
  const frame = (now) => {
    const dt = Math.min(.05, (now - last) / 1000); last = now;
    if (!drawGlow(now / 1000, dt)) { dockGlow.running = false; return; }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

function drawGlow(t, dt) {
  const c = $("#dock-glow");
  if (!voiceOpen()) { c.getContext("2d").clearRect(0, 0, c.width, c.height); return false; }
  if (!dockGlow.size) {
    const r = c.getBoundingClientRect(), d = Math.min(2, devicePixelRatio || 1);
    c.width = Math.max(1, Math.round(r.width * d)); c.height = Math.max(1, Math.round(r.height * d));
    dockGlow.size = true;
  }
  if (!dockGlow.colors) dockGlow.colors = glowColors();
  const col = dockGlow.colors, target = glowTarget(), W = dockGlow.w;
  let alive = !!target;
  for (const k of GLOW_MODES) { W[k] += ((k === target ? 1 : 0) - W[k]) * Math.min(1, dt * (reduceMotion ? 60 : 2.6)); if (W[k] > .004) alive = true; }
  // 音量：起得快（约 0.1 秒）、落得慢（约 0.4 秒）；talk 是更慢的「在说话」，有声时整体更亮
  const raw = target === "iris" ? pcmLevel() : (target === "you" || target === "dict") ? micLevel(dockGlow.mic) : 0;
  dockGlow.lvl += (raw - dockGlow.lvl) * Math.min(1, dt * (raw > dockGlow.lvl ? 11 : 2.6));
  dockGlow.talk += ((raw > .12 ? 1 : 0) - dockGlow.talk) * Math.min(1, dt * 1.6);
  if (dockGlow.since || dockGlow.note || dockGlow.flash) dockTimer();
  const ctx = c.getContext("2d"), w = c.width, h = c.height;
  ctx.clearRect(0, 0, w, h);
  if (!alive) return false;
  ctx.globalCompositeOperation = col.dark ? "lighter" : "source-over";
  const L = dockGlow.lvl, talk = dockGlow.talk, still = reduceMotion ? 0 : 1;
  // n 团光沿底边排开，各自慢慢漂；高度 = 底 + 音量（每团的份额不同，音量变化时高低错落）
  const blobs = (rgb, base, gain, alpha, n = 4, drift = 1) => {
    for (let i = 0; i < n; i++) {
      const x = w * (.1 + .8 * i / (n - 1)) + Math.sin(t * .28 * drift + i * 1.7) * w * .06 * still;
      const share = .62 + .38 * Math.sin(t * .55 * drift + i * 2.3) * still;
      const hh = h * (base + gain * L * share), rx = w * .44;
      ctx.save(); ctx.translate(x, h); ctx.scale(1, Math.max(.01, hh / rx));
      const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
      g.addColorStop(0, `rgba(${rgb},${alpha})`); g.addColorStop(.55, `rgba(${rgb},${alpha * .33})`); g.addColorStop(1, `rgba(${rgb},0)`);
      ctx.fillStyle = g; ctx.fillRect(-rx, -rx, rx * 2, rx * 2); ctx.restore();
    }
  };
  const k = col.dark ? 1 : .8;
  if (W.connecting > .004) {
    const x = w * (.5 + .4 * Math.sin(t * 1.3) * still), rx = w * .4;
    ctx.save(); ctx.translate(x, h); ctx.scale(1, h * .3 / rx);
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, rx);
    g.addColorStop(0, `rgba(${col.iris},${.5 * k * W.connecting})`); g.addColorStop(1, `rgba(${col.iris},0)`);
    ctx.fillStyle = g; ctx.fillRect(-rx, -rx, rx * 2, rx * 2); ctx.restore();
  }
  if (W.iris > .004) blobs(col.iris, .16, .62, (.3 + .28 * talk) * k * W.iris);
  if (W.you > .004) blobs(col.you, .1, .55, (.16 + .26 * talk) * k * W.you);
  if (W.think > .004) {
    const b = .17 + .04 * Math.sin(t * 1.1) * still, flow = Math.sin(t * .6);
    blobs(col.think, b, 0, .26 * k * W.think * (.6 + .4 * flow), 3, 1.6);
    blobs(col.iris, b * .85, 0, .2 * k * W.think * (.6 - .4 * flow), 3, 2.1);
  }
  if (W.muted > .004) blobs(col.you, .05, 0, .08 * k * W.muted);
  // 通话中打字：通话还在，珊瑚色的光压得很低，慢慢呼吸
  if (W.held > .004) blobs(col.iris, .09 + .025 * Math.sin(t * 1.4) * still, 0, (.2 + .06 * Math.sin(t * 1.4) * still) * k * W.held);
  if (W.dict > .004) blobs(col.you, .06, .3, (.14 + .22 * talk) * k * W.dict);
  // 等你说完：你的暖白光压低，慢慢呼吸（话还在你这边，Iris 在等）
  if (W.wait > .004) blobs(col.you, .08 + .02 * Math.sin(t * 1.1) * still, 0, (.13 + .05 * Math.sin(t * 1.1) * still) * k * W.wait);
  ctx.globalCompositeOperation = "source-over";
  return true;
}
// 每天第一次打开：通话钮外泛一圈涟漪，只一次
setTimeout(() => {
  try {
    const today = new Date().toDateString();
    if (localStorage.getItem("callHintDay") === today) return;
    localStorage.setItem("callHintDay", today);
  } catch { return; }
  if (!state.awake) $("#call-btn").classList.add("hint");
}, 1200);

// 静音：通话不断、Iris 照常说，只是先不收你这边的声音；再点一下继续。结束通话时复位
$("#mute-btn").addEventListener("click", () => {
  haptic("tick");
  hf.userMuted = !hf.userMuted;
  if (hf.userMuted) pauseMic(); // 底栏中间写着“已静音 · 通话没断”，不再弹提示
  else if (state.awake && hf.on) unmuteMic();
  voiceVisual();
});

// 在听：麦克风开着、没暂停（打字时、悬浮窗点了暂停时会暂停）
const listeningOn = () => hf.on && !hf.muted;
// ◉ 通话：开始（Iris 醒来，一直听）/ 结束（Iris 睡着）。白天学的东西每天凌晨 4 点自动整理
$("#call-btn").addEventListener("click", () => {
  unlockAudio();
  haptic(state.awake ? "tick" : "confirm");
  $("#call-btn").classList.remove("hint");
  if (state.awake && !hf.error) { hc.callTyping = false; sleepIris(); selectDockMode("message"); closeComposer(); return; }
  wakeIris();
});
// 通话中点 ⌨：先停下听，打字（可以加截图），发完接着听
// 触屏在 touchend 里打开并取消默认：手机不再补发那次“按下 / 点击”，不会落到刚换上来的输入框按钮上把焦点抢走
const openCallTyping = () => { haptic("tick"); openComposer({focus:true, placeholder:"打字给 Iris"}); };
$("#call-type").addEventListener("touchend", (e) => { if (e.cancelable) { e.preventDefault(); openCallTyping(); } });
$("#call-type").addEventListener("click", openCallTyping);

// ---------- 首页：Iris ----------

const voiceOpen = () => currentPage === "home";
let voiceTimer;

// 别处（资料页“陪我聊”）要进入语音：就是回到首页
function enterVoice() {
  showPage("home");
}

function enterHome() {
  state.mode = "voice";
  clearInterval(voiceTimer);
  voiceTimer = setInterval(voiceVisual, 120);
  applyCaptions();
  if (state.awake && !hf.on && !hf.connecting && hc.mode === "call") wakeIris(); // 从打字页回来：接着听
  voiceVisual();
  topCallBadge();
  setTimeout(maybeShowRelease, 500);
}

// 离开首页只收起本页的输入和动效。通话由挂断按钮结束。
function closeVoiceScreen() {
  cancelDictation();
  if (!state.awake && !hf.on && !hf.connecting) stopPlayback();
  clearInterval(voiceTimer);
  state.mode = "chat";
}

// 点一下 Iris：醒来，免按键对话，直接开口说
let voiceIntent = 0;
async function wakeIris({keepMode = false} = {}) {
  if (!keepMode) selectDockMode("call");
  const intent = ++voiceIntent;
  unlockAudio();
  state.awake = true;
  if (!hf.on) { hf.error = ""; hf.connecting = true; }
  Iris.setCallActive(true);
  voiceVisual();
  try {
    await ensureConversation();
  } catch (err) {
    if (intent !== voiceIntent) return false;
    state.awake = false;
    hf.connecting = false;
    voiceVisual();
    return toast(err.message, 5000);
  }
  if (intent !== voiceIntent || !state.awake) return false;
  if (!hf.on) await hfStart();
  else if (hf.muted && !hf.userMuted) unmuteMic();
  if (hf.userMuted && hf.on && !hf.muted) pauseMic();
  if (intent !== voiceIntent) return false;
  if (!hf.on) state.awake = false; // 没拿到麦克风
  voiceVisual();
  return hf.on;
}

// 暂停：麦克风保持开着、声音不处理（这样悬浮窗上也能随时继续）；后台服务不停
function pauseMic() {
  if (!hf.on) return voiceVisual();
  hf.muted = true;
  liveVoice?.pause();
  hf.chunks = [];
  if (hf.state === "capturing") hf.state = "listening";
  Iris.level(0);
  voiceVisual();
}

function unmuteMic() {
  hf.muted = false;
  hf.lastFrameAt = Date.now();
  liveVoice?.resume();
  hfListen();
  voiceVisual();
}

function sleepIris() {
  hf.error = "";
  clearEdgeFeedback();
  voiceIntent++;
  if (edgeRequest) {
    const transaction=edgeRequest;edgeRequest=null;transaction.cancelled=true;
    rollbackEdgeAttachment(transaction);
    irisPlugin()?.edgeReady?.({id:transaction.id,success:false,cancelled:true}).catch(()=>{});
  }
  if (state.awake) lastHangupAt = Date.now();
  state.awake = false;
  hf.userMuted = false;
  hfStop(); // Also invalidate a microphone start that is still waiting for permission.
  stopPlayback();
  voiceVisual();
}

// Iris 的样子和下面一行字：沉睡、醒着、在听、在想、在说、整理中
function voiceVisual() {
  Iris.setCallActive(state.awake || hf.on || hf.connecting);
  if (!voiceOpen()) return;
  const capturing = listeningOn() && hf.state === "capturing";
  let mode, text, voiceState="off";
  if (state.organizing) [mode, text] = ["organizing", "正在整理 · 说错的词沉底入库"];
  else if (hf.error) { [mode, text] = ["awake", hf.error+" · 点右上角重试"]; voiceState="error"; }
  else if (!state.awake) [mode, text] = ["sleep", ""];
  else if (hf.connecting) { [mode,text]=["thinking",hf.recovering?"网络断了 · 重连中…":"连接中…"];voiceState="connecting"; }
  else if (capturing) { [mode, text] = ["listening", "Iris 在听"]; voiceState="capturing"; }
  else if (hf.state==='continuing' && listeningOn()) { [mode,text]=["listening","等你说完"];voiceState="continuing"; }
  // 流式回复还没收完时也可能已经出声；播放优先于请求状态。
  else if (speech.playing || pcm.sources.size) { [mode, text] = ["speaking", "Iris 正在说话"];voiceState="speaking";hf.materialsNote=false; }
  else if (state.sending) { [mode, text] = ["thinking", hf.materialsNote ? "在读资料" : "Iris 正在想…"];voiceState=hf.materialsNote?"reading":"processing"; }
  else if (hf.userMuted) { [mode,text]=["awake","已静音"];voiceState="muted"; }
  else if (hf.muted || hf.focusPaused) { [mode,text]=["awake","收音已暂停"];voiceState="paused"; }
  else if (listeningOn()) { [mode, text] = ["awake", "可以开口了"];voiceState="waiting"; }
  else { [mode, text] = ["awake", "麦克风没开 · 点右上角重试"];voiceState="error"; }
  Iris.setMode(mode);
  Iris.dim(state.awake && !listeningOn());
  if (mode === "speaking") Iris.level(pcmLevel());
  else if (mode !== "listening") Iris.level(0);
  // 通话中不写「在听 / 在说」：交给底光。只有出错、被系统暂停时写一行字，其余时候显示通话时长
  dockGlow.voice = state.awake || hf.connecting ? voiceState : "off";
  if (!state.awake) dockGlow.since = 0;
  else if (!dockGlow.since && voiceState !== "connecting" && voiceState !== "error") dockGlow.since = Date.now();
  // 底栏中间：计时一直走（说明通话还连着）；需要解释的状态在前面加一个词。出错、连接中只写那句话
  dockGlow.note = voiceState === "error" || voiceState === "connecting" ? text : "";
  // 去打字时暂停的收音不写（输入框已经说明了），发出去到 Iris 开口前也不会闪一下“收音已暂停”
  dockGlow.word = voiceState === "paused" && hc.pausedHf ? "" : ["muted", "paused", "continuing", "reading"].includes(voiceState) ? text : "";
  $("#home-status").setAttribute("aria-label", text || "与 Iris 通话");
  $("#bar-live").dataset.voiceState=voiceState;
  dockTimer();
  wakeGlow();
  const call = $("#call-btn");
  call.setAttribute("aria-label", hf.error ? "重试语音通话" : state.awake ? "挂断" : "和 Iris 通话");
  call.toggleAttribute("data-live", !!state.awake && !hf.error); // 右上角：通话中是红色挂断
  const mute = $("#mute-btn");
  mute.setAttribute("aria-pressed", String(!!hf.userMuted));
  mute.setAttribute("aria-label", hf.userMuted ? "取消静音" : "静音");
  if (typeof updateBar === "function") updateBar();
  bubbleState(!state.awake ? "sleep" : listeningOn() ? mode : "paused");
  document.body.classList.toggle("iris-awake", state.awake);
  document.body.dataset.iris = mode; // 底栏麦克风的光环跟着状态动
}

// 字幕：和回答卡片一起，默认显示；设置里可以关掉（语音对话只听不看，练听力）。打字、截图提问的回答总是显示
function applyCaptions() {
  $("#vs-captions").classList.toggle("no-captions", !state.captions);
}
// ===== 左右划：右划拉出功能（抽屉）；在 GAP 库里左划，整屏滑进图谱（图谱里再去土星）=====
// 只有一个数 nav.x：前景的横向位移（px）。0 = 当前页面，-屏宽 = 右边那一层（图谱或土星），+抽屉宽 = 功能。
// 手指按住拖，前景跟手；雾固定在屏幕上，只挪三成（视差）；往土星那边雾慢慢沉进深空。松手过了一半就过去，不到就弹回。
// 点按与滑动尾随 click 的识别统一在 interaction.js；新输入不等待动画。
const nav = { x: 0, target: 0, raf: 0, drag: null, irisOn: true, spring: null, anims: [], settled: [] };
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
let drawerWidth = 0; // 每帧都读 offsetWidth 会逼浏览器排版，记下来，窗口变了再量
const drawerW = () => drawerWidth || (drawerWidth = $("#drawer").offsetWidth || 272);
function navTarget() {
  const b = document.body.classList;
  if (b.contains("drawer-open") && !isWide()) return drawerW();
  return 0;
}
const navEls = { home: $("#home"), stage: $("#iris-stage"), veil: $("#home-veil"), drawer: $("#drawer"),
  shade: $("#drawer-shade"), backdrop: $("#drawer-backdrop"), main: $("#main") };
// 某个位置 x 时每个图层该是什么样。只有 transform / opacity：合成器直接挪图层，不用重新排版
function navStyles(x) {
  const W = innerWidth, dw = drawerW();
  const hx = Math.min(0, x); // 只有去右边那一层时页面才跟着走；拉功能栏时页面不动，功能栏盖上来
  const drawerEdge = Math.min(dw, Math.max(0, x));
  const move = (px) => (px ? `translate3d(${px}px,0,0)` : "");
  return [
    [navEls.home, { transform: move(hx) }],
    [navEls.main, { transform: currentPage !== "home" ? move(hx) : "" }], // 页面上往左拖进土星：页面也跟着走
    [navEls.stage, { transform: move(-hx) }], // 雾不跟着前景走，在里面自己挪三成
    [navEls.backdrop, { opacity: x > 0 ? Math.min(1, x / dw).toFixed(3) : "" }],
    [navEls.drawer, { transform: `translate3d(${drawerEdge - dw}px,0,0)` }],
    [navEls.shade, { transform: move(drawerEdge), opacity: (drawerEdge / dw).toFixed(3) }],
    [navEls.veil, { opacity: (x < 0 ? 0.72 * Math.min(1, -x / W) : 0).toFixed(3) }],
  ];
}
// 不是图层位移的那部分：雾的视差、土星开始画、雾停不停
function navSide(x) {
  const W = innerWidth, dw = drawerW();
  Iris.pan(Math.min(0, x) * 0.3);
  // 停在土星上、或抽屉完全打开时，底下的雾定格（盖着深色 / 毛玻璃，看不出来），省 GPU；一拖动就接着流
  const irisOn = currentPage === "home" && !((x <= -W || x >= dw) && !nav.drag && !nav.spring);
  if (irisOn !== nav.irisOn) { nav.irisOn = irisOn; Iris.show(irisOn); }
}
function navApply() {
  const x = nav.x;
  if (isWide()) { // 宽屏：抽屉常驻，土星整页滑进来（CSS 管）
    for (const el of [navEls.home, navEls.stage, navEls.drawer]) el.style.transform = "";
    navEls.veil.style.opacity = 0;
    Iris.pan(0);
    return;
  }
  for (const [el, css] of navStyles(x)) Object.assign(el.style, css);
  navEls.backdrop.style.display = x > 0 ? "block" : "";
  navSide(x);
}
// 松手后的动画：临界阻尼弹簧。接着手指甩出去的速度走，约 0.35 秒落位，不回弹（和 iOS 的页面切换一个手感）。
// 位置是时间的公式，所以整段可以提前算好交给合成器（Web Animations）去播：JS 忙的时候（流式回答、加载数据）也不掉帧。
// 中途再按下、或者目标变了，就按公式算出此刻的位置和速度，从那儿接着来。
const SPRING_W = reduceMotion ? 40 : (2 * Math.PI) / 0.4;
function springAt(s, t) {
  const a = s.from - s.to, b = s.v + SPRING_W * a, e = Math.exp(-SPRING_W * t);
  const x = s.to + (a + b * t) * e;
  return { x: Math.min(s.hi, Math.max(s.lo, x)), v: (b - SPRING_W * (a + b * t)) * e };
}
function navStop() { // 停在此刻的位置（按下去、换目标时）
  const s = nav.spring;
  if (!s) return 0;
  const { x, v } = springAt(s, (performance.now() - s.t0) / 1000);
  nav.spring = null;
  cancelAnimationFrame(nav.raf);
  nav.raf = 0;
  nav.x = x;
  navApply(); // 先把此刻的位置写进内联样式，再撤掉动画，中间不会闪
  for (const a of nav.anims) a.cancel();
  nav.anims = [];
  return v;
}
function navAnimate(v0 = 0) {
  v0 += navStop();
  const from = nav.x, to = nav.target;
  const s = { from, to, v: v0, lo: Math.min(from, to), hi: Math.max(from, to), t0: performance.now() };
  let T = 0; // 什么时候算落定：离终点不到半个像素、也几乎不动了
  while (T < 1.2) { T += 1 / 120; const p = springAt(s, T); if (Math.abs(p.x - to) < 0.5 && Math.abs(p.v) < 30) break; }
  nav.spring = s;
  if (!isWide()) {
    const frames = new Map();
    for (let i = 0, n = Math.ceil(T * 60); i <= n; i++) // 每 1/60 秒一个关键帧，中间合成器自己插值（120Hz 也顺）
      for (const [el, css] of navStyles(springAt(s, (T * i) / n).x)) {
        if (!frames.has(el)) frames.set(el, []);
        frames.get(el).push(Object.fromEntries(Object.entries(css).map(([k, val]) => [k, val || (k === "opacity" ? "0" : "none")])));
      }
    navEls.backdrop.style.display = Math.max(from, to) > 0 ? "block" : "";
    nav.anims = [...frames].filter(([, f]) => f.some((k, i) => i && JSON.stringify(k) !== JSON.stringify(f[0])))
      .map(([el, f]) => el.animate(f, { duration: T * 1000, easing: "linear", fill: "forwards" }));
  }
  const step = (now) => {
    if (nav.spring !== s) return;
    const t = (now - s.t0) / 1000;
    if (t >= T) return navSettle(s);
    nav.x = springAt(s, t).x;
    navSide(nav.x); // 图层交给动画，这里只管雾和土星
    nav.raf = requestAnimationFrame(step);
  };
  nav.raf = requestAnimationFrame(step);
}
function navSettle(s) {
  nav.spring = null;
  nav.raf = 0;
  nav.x = s.to;
  navApply();
  for (const a of nav.anims) a.cancel();
  nav.anims = [];
  // 土星只在图谱页、土星形态、抽屉收着时画；抽屉完全盖上或去了别的页就停
  if (currentPage === "graph" && gapMap?.mode === "saturn" && nav.x === 0) saturnShow(); else saturnHide();
  for (const fn of nav.settled.splice(0)) fn();
}
// 等这次滑动落定再做（拉数据、重绘列表）：动画中途插进来的活会让它顿一下
function afterNav(fn) {
  if (nav.spring || nav.drag) nav.settled.push(fn);
  else fn();
}
function navGo(v = 0) {
  if (nav.drag) return;
  nav.target = navTarget();
  if (nav.spring ? nav.spring.to !== nav.target : nav.target !== nav.x) navAnimate(v);
}
new MutationObserver(() => { navGo(); if (!nav.spring && !nav.drag) navApply(); })
  .observe(document.body, { attributes: true, attributeFilter: ["class"] });
addEventListener("resize", () => { navStop(); drawerWidth = 0; nav.x = nav.target = navTarget(); navApply(); });

function dragStart(from, x, y, pointerId) {
  navStop(); // 动画中按下：停在手指底下，接着跟手
  nav.drag = { pointerId, from, x0: x, y0: y, base: nav.x, axis: null, vx: 0, lx: x, lt: performance.now() };
}
function dragMove(x, y) {
  const d = nav.drag;
  if (!d) return;
  const dx = x - d.x0, dy = y - d.y0;
  if (!d.axis) {
    if (Math.hypot(dx, dy) < 6) return;
    const closing = d.from === "drawer" && document.body.classList.contains("drawer-open");
    const directed = closing ? -dx : dx;
    if (directed < -6 || Math.abs(dy) > Math.abs(dx) * 1.2 || !document.getSelection()?.isCollapsed) {
      nav.drag = null;
      navGo();
      return;
    }
    if (directed < 6 || directed <= Math.abs(dy)) return;
    d.axis = "x";
    window.TapControl?.claim(d.pointerId);
    exitArmedAt = null;
  }
  const now = performance.now();
  d.vx = d.vx * 0.5 + ((x - d.lx) / Math.max(8, now - d.lt)) * 0.5;
  d.lx = x; d.lt = now;
  const lo = 0, hi = isWide() ? 0 : drawerW();
  nav.x = Math.min(hi, Math.max(lo, d.base + dx));
  navApply();
}
function dragEnd() {
  const d = nav.drag;
  nav.drag = null;
  if (!d || d.axis !== "x") { navGo(); return; } // 只是点了一下（没拖）：滑到一半被按停的动画接着走完
  learnedSwipe();
  const v = performance.now() - d.lt < 100 ? d.vx : 0; // 停住后再松手，不沿用前面那次甩动速度。
  let dest;
  dest = v > 0.5 ? "drawer" : v < -0.5 ? "home" : nav.x > drawerW() / 2 ? "drawer" : "home";
  if (isWide() && dest === "drawer") dest = "home";
  const b = document.body.classList;
  b.toggle("drawer-open", dest === "drawer");
  navGo(v * 1000); // 手指甩出去的速度（px/s）交给弹簧，松手那一下不断档
}
// 只在系统返回区内侧识别右拖。交互控件优先处理自己的手势。
const drawerControls = [
  "input, textarea, select, [contenteditable=true], [role=slider], audio, video, iframe",
  "#home-bar, .sheet, .cat-pills, .grouped-review-tabs, .rv-bars, .pn-shield, .pn-selector, .pn-repeat",
].join(", ");
// 这次按下已经被菜单接走（往右拖开菜单）：页面自己的横划（如复习卡片）就不要再处理
const drawerSwipeOwns = (pointerId) => nav.drag?.pointerId === pointerId && nav.drag.axis === "x";
function startDrawerSwipe(e, from = "page") {
  // 复习页的左右划留给翻卡（2026-12-02 用户要求）：菜单只用左上角 ☰ 打开
  if (from === "page" && currentPage === "grouped-review") return;
  if (!e.isPrimary || e.button !== 0 || isWide() || keyboardUp() || subLevel()
      || document.body.classList.contains("drawer-open") || e.target.closest(drawerControls)
      || !document.getSelection()?.isCollapsed) return;
  const inset = parseFloat(document.documentElement.style.getPropertyValue("--system-gesture-left"));
  const start = Math.max(0, Number.isFinite(inset) ? inset : 24);
  if (e.clientX >= start && e.clientX < start + Math.min(112, innerWidth * 0.28)) {
    dragStart(from, e.clientX, e.clientY, e.pointerId);
  }
}
// 旧版安卓 App（1.0.12 及更早）在左边缘中间留了一段 200dp 给网页：系统返回在那段划不出来，
// 触摸反而送到网页，而网页只在更靠里的地方接菜单手势，于是贴边划什么也不发生。1.0.14 起已去掉这段。
// 旧版 App 里，网页把从边缘起手的右划当成系统返回，走同一个 irisBack()：关浮层、回上一层、再按一次退出。
let legacyEdge = false, edgeBack = null;
setTimeout(() => irisPlugin()?.appInfo?.().then((r) => {
  const v = String(r?.version || "").split(".").map(Number);
  legacyEdge = v.length >= 3 && v.every(Number.isFinite) && v[0] * 1e6 + v[1] * 1e3 + v[2] < 1000014;
}).catch(() => {}), 0);
addEventListener("pointerdown", (e) => {
  edgeBack = null;
  if (!legacyEdge || !e.isPrimary || e.pointerType !== "touch") return;
  const inset = parseFloat(document.documentElement.style.getPropertyValue("--system-gesture-left"));
  if (e.clientX < Math.max(16, Number.isFinite(inset) ? inset : 24)) edgeBack = { id: e.pointerId, x: e.clientX, y: e.clientY };
}, true);
addEventListener("pointermove", (e) => {
  if (edgeBack?.id !== e.pointerId) return;
  const dx = e.clientX - edgeBack.x, dy = Math.abs(e.clientY - edgeBack.y);
  if (dy > 40 && dy > dx) { edgeBack = null; return; }
  if (dx > 48 && dx > dy * 1.5) { edgeBack = null; haptic("tick"); window.irisBack(); }
}, true);
for (const t of ["pointerup", "pointercancel"]) addEventListener(t, () => { edgeBack = null; }, true);

// Both graph canvases keep their normal pointerdown and capture, so taps and
// two-finger gestures still work. Only a single rightward drag moves the drawer.
function graphDrawerPointer(e) {
  if (e.type === "pointerdown") {
    if (e.isPrimary) startDrawerSwipe(e, "canvas");
    else if (nav.drag?.from === "canvas") { nav.drag = null; navGo(); }
    return false;
  }
  const d = nav.drag;
  if (d?.from !== "canvas" || d.pointerId !== e.pointerId) return false;
  if (e.type === "pointermove") {
    dragMove(e.clientX, e.clientY);
    return !!nav.drag;
  }
  if (e.type === "pointerup") dragEnd();
  else { nav.drag = null; navGo(); }
  return d.axis === "x";
}
$("#home-menu").addEventListener("click", () => toggleDrawer());
$("#home").addEventListener("pointerdown", startDrawerSwipe);
$("#main").addEventListener("pointerdown", startDrawerSwipe);
addEventListener("pointerdown", e => {
  if (!e.isPrimary && nav.drag) { nav.drag = null; navGo(); }
}, true);
for (const el of [$("#drawer"), $("#drawer-backdrop")]) {
  el.addEventListener("pointerdown", (e) => {
    if (e.isPrimary && e.button === 0 && (nav.x > 0 || document.body.classList.contains("drawer-open")) && !isWide())
      dragStart("drawer", e.clientX, e.clientY, e.pointerId);
  });
}
addEventListener("pointermove", e => { if (nav.drag?.pointerId === e.pointerId && nav.drag.from !== "canvas") dragMove(e.clientX,e.clientY); });
addEventListener("pointerup", e => { if (nav.drag?.pointerId === e.pointerId && nav.drag.from !== "canvas") dragEnd(); });
addEventListener("pointercancel", e => {
  if (nav.drag?.pointerId !== e.pointerId) return;
  nav.drag = null; navGo(); // 交给系统竖向滚动后，暂停的动画也要继续。
});

function learnedSwipe() {
  try { localStorage.setItem("swipeLearned", "1"); } catch {}
}

// 土星近景放在 iframe 里（three.js），是 GAP 视图的一种形态：挂在图谱那一层里，切到土星才露出来；看不见时让它停下不画
let saturnFrame = null, saturnShown = false, saturnFilter = null; // 筛选记下来：土星晚装好时补发
function saturnTell(msg) { saturnFrame?.contentWindow?.postMessage(msg, location.origin); }
function saturnShowMsg() {
  const cs = getComputedStyle(document.documentElement);
  return { type: "saturn:show", near: true, sat: cs.getPropertyValue("--sat").trim(), sab: cs.getPropertyValue("--sab").trim() };
}
function saturnMount() {
  if (saturnFrame) return;
  saturnFrame = h("iframe", { src: "/static/saturn.html?hosted=1&v=20261129-drawer2", title: "GAP：土星近景" });
  $("#graph-saturn").append(saturnFrame);
}
function saturnShow() {
  if (saturnShown) return;
  saturnShown = true;
  if (!saturnFrame) saturnMount();
  else saturnTell(saturnShowMsg());
}
// 打开 App 稍等一会儿、手机闲下来时，先把土星（three.js）在后台装好：第一次切过去不用现场加载，不会顿
setTimeout(() => (window.requestIdleCallback || ((f) => setTimeout(f, 0)))(saturnMount, { timeout: 4000 }), 2500);
function saturnHide() {
  if (!saturnShown) return;
  saturnShown = false;
  saturnTell({ type: "saturn:hide" });
}
// 原生返回每次只收起当前最上面的一层。
function dismissForBack() {
  if (typing()) { document.activeElement.blur(); return true; }
  if (document.fullscreenElement) { document.exitFullscreen().catch(() => {}); return true; }
  const b = document.body.classList;
  const dialog = [...document.querySelectorAll(".dialog-overlay, .gl-pop, .pr-overlay")].pop();
  if (dialog) { dialog.click(); return true; }
  if (closeLightbox()) return true;
  if (closeSheet()) return true; // 卡片详情盖在 GAP 视图上：先关卡片
  if (b.contains("drawer-open")) { b.remove("drawer-open"); return true; }
  if (window.MessageActions?.close() || closeMessageTools()) return true;
  if (currentPage === "graph" && gapMap?.back()) return true;
  if (currentPage === "listen" && window.ListenLab?.back()) return true; // 听力总览：先关总览
  if (currentPage === "chat" && !$("#attach-menu").classList.contains("hidden")) { toggleAttachMenu(false); return true; }
  if (!$("#plus-menu").classList.contains("pm-closed")) { closePlusMenu(); return true; }
  if (currentPage === "home" && hc.take) { cancelDictation(); return true; }
  if (activeRewrite) { if(!state.sending)activeRewrite.cancel();return true; }
  if (currentPage === "home" && b.contains("composing")) { closeComposer(); return true; }
  if (currentPage === "home" && Listen.state()?.startsWith("open:")) { Listen.collapse(); return true; } // 精听视频窗：缩成细条
  return pageBack();
}
document.addEventListener("click", () => { exitArmedAt = null; }, true);
window.irisBack = () => {
  if (nav.drag) { nav.drag = null; navGo(); }
  if (dismissForBack()) { exitArmedAt = null; return true; }
  const now = performance.now();
  if (exitArmedAt !== null && now - exitArmedAt < 2000) {
    exitArmedAt = null;
    return false; // Android 将任务移到后台，前台语音服务继续运行。
  }
  exitArmedAt = now;
  toast("再按一次退出", 2000);
  return true;
};

// 各处按钮共用 interaction.js 的点按识别，包括动画中和列表重绘中的点按。

// ---------- 功能栏里的“历史对话”：常驻在功能菜单下面，按今天 / 昨天 / 前 7 天 / 更早分组，点一条切过去 ----------
const drawerHist = { days: [], rendered: null, viewing: null };
const drawerHistList = h("div", { class: "dh-list" });
$("#drawer-history").append(
  h("div", { class: "dh-head" }, h("span", {}, "历史对话"),
    h("button", { type: "button", class: "dh-new", onclick: newSession }, svgIcon('<path d="M12 5v14M5 12h14"/>'), "新对话")),
  drawerHistList);
function svgIcon(paths) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = paths;
  return svg;
}
let drawerHistRetry = 0;
async function loadDrawerHistory() {
  const days = await api("/api/sessions").catch(() => null);
  if (days) drawerHist.days = days;
  renderDrawerHistory();
  // 以前的会话还没有短名：服务器在后台起，过一会儿再拉一次
  clearTimeout(drawerHistRetry);
  if (days?.some((d) => !d.short)) drawerHistRetry = setTimeout(() => {
    if (document.body.classList.contains("drawer-open") || isWide()) api("/api/sessions").then((x) => { drawerHist.days = x; renderDrawerHistory(); }).catch(() => {});
  }, 6000);
}
// 列表里一条会话叫什么：AI 起的短名（改过名就是你起的名字）；还没起好先用话题，再没有就是「新对话」
function sessionLabel(d) {
  if (d.short) return d.short;
  if (d.named) return d.title;
  const topic = (d.topic || "").split(" · ")[0].trim();
  return topic ? (topic.length > 12 ? topic.slice(0, 12) + "…" : topic) : "新对话";
}
const dayShift = (key, n) => { const t = new Date(key + "T12:00:00"); t.setDate(t.getDate() + n); return ymd(t); };
function sessionGroup(d) {
  const today = todayKey(), day = d.active_day || d.day;
  if (day >= today) return "今天";
  if (day === dayShift(today, -1)) return "昨天";
  if (day > dayShift(today, -7)) return "前7天";
  return "更早";
}
function sessionTime(d, group) {
  const t = new Date(d.last_active);
  if (isNaN(t)) return "";
  if (group === "今天" || group === "昨天") return `${String(t.getHours()).padStart(2, "0")}:${String(t.getMinutes()).padStart(2, "0")}`;
  if (group === "前7天") return "周" + "日一二三四五六"[t.getDay()];
  return `${t.getMonth() + 1}/${t.getDate()}`;
}
function renderDrawerHistory() {
  const box = $("#drawer-history");
  if (window.TapControl?.deferRender(box, renderDrawerHistory)) return;
  const current = currentPage === "history" ? drawerHist.viewing : state.convId;
  const key = JSON.stringify([drawerHist.days.map((d) => [d.conversation_id, d.short, d.title, d.topic, d.last_active]), current, todayKey()]);
  renderDrawerFoot();
  if (key === drawerHist.rendered) return; // 相同数据的后台刷新不重建节点（正在按的那一条不会被换掉）
  drawerHist.rendered = key;
  const rows = [];
  let last = null;
  for (const d of drawerHist.days) {
    const group = sessionGroup(d);
    if (group !== last) { rows.push(h("div", { class: "dh-group" }, group)); last = group; }
    rows.push(h("button", {
      type: "button", class: `dh-item${d.conversation_id === current ? " active" : ""}`, title: d.named ? d.title : "",
      onclick: () => {
        drawerHist.viewing = d.conversation_id;
        document.body.classList.remove("drawer-open");
        openDay(d.conversation_id);
      },
      oncontextmenu: (e) => { e.preventDefault(); renameSession(d.conversation_id, d.short || d.title); },
    }, h("span", { class: "dh-title" }, sessionLabel(d)), h("span", { class: "dh-time" }, sessionTime(d, group))));
  }
  if (!rows.length) rows.push(h("div", { class: "dh-empty" }, "还没有对话"));
  drawerHistList.replaceChildren(...rows);
}
// 左下角：头像（账号名的第一个字）和账号名
function renderDrawerFoot() {
  const name = state.status?.username || "";
  const who = $("#drawer-who");
  if (!who || who.dataset.name === name) return;
  who.dataset.name = name;
  who.hidden = !name;
  who.replaceChildren(h("span", { class: "df-avatar" }, name.slice(0, 1).toUpperCase()), h("span", { class: "df-name" }, name));
}
// 功能菜单不标“当前在哪一页”；只有按下去的那一下，浮出一条很淡的胶囊底色
$(".drawer-nav").addEventListener("pointerdown", (e) => {
  const item = e.target.closest(".nav-item, .dh-item");
  if (!item || !e.isPrimary) return;
  item.classList.add("pressed");
  const off = () => { setTimeout(() => item.classList.remove("pressed"), 220); removeEventListener("pointerup", off); removeEventListener("pointercancel", off); };
  addEventListener("pointerup", off); addEventListener("pointercancel", off);
});
// 每次拉出功能栏：列表刷新一下（新起好的短名、新的一天）
// 只在“刚拉开”那一下刷新，并且等滑动落定：动画中途拉数据、重绘会顿一下
let drawerWasOpen = false;
new MutationObserver(() => {
  const open = document.body.classList.contains("drawer-open");
  if (open && !drawerWasOpen) afterNav(loadDrawerHistory);
  drawerWasOpen = open;
}).observe(document.body, { attributes: true, attributeFilter: ["class"] });
loadDrawerHistory();

// 页面里的下一层：历史里点开的某一天、资料详情、新建资料的表单——先退回页面本身
function pageBack() {
  const sub = subLevel();
  if (sub) { returnFromSubpage(); return true; }
  return false;
}
addEventListener("message", (e) => {
  if (e.origin !== location.origin || !e.data || e.source !== saturnFrame?.contentWindow) return;
  const m = e.data;
  if (m.type === "saturn:ready") { if (saturnFilter) saturnTell(saturnFilter); if (saturnShown) saturnTell(saturnShowMsg()); }
  else if (m.type === "saturn:open-gap") openUnitSheet(m.unitId, m.gapId); // 点了石头：和图谱同一张卡片详情
  else if (m.type === "saturn:close") window.irisBack();
  else if (m.type === "saturn:haptic") haptic(m.kind);
  else if (m.type === "saturn:discuss") { // 点了“和 Iris 聊这个”：回到 Iris，她醒来就问这一条
    if (currentPage !== "home") showPage("home");
    recallAsk({ gap_id: m.gapId });
  }
});
addEventListener("keydown", (e) => {
  if (currentPage !== "home" || e.target.closest("input, textarea")) return;
  const b = document.body.classList;
  if (e.key === "ArrowRight") b.remove("drawer-open");
  else if (e.key === "ArrowLeft") !isWide() && b.add("drawer-open");
});

// ---------- 首页的对话流 ----------
// 今天的对话从下往上排，越往上越淡，往上滑能看今天更早的。闲聊是字幕；
// 回答了学习点（带 [GAP:…]）、截图提问、精听放原声的，这一轮的回答是卡片
const STREAM_TURNS = 60; // 首页最多留多少轮（更早的去抽屉“历史”看）
function newTurn() {
  showGreeting(false);
  const box = $("#vs-captions");
  for (const id of ["vs-you", "vs-card", "gap-chips", "vs-ai"]) box.querySelector(`#${id}`)?.removeAttribute("id");
  box.append(h("div", { class: "vs-turn" },
    h("div", { id: "vs-you", class: "vs-line you" }),
    h("div", { id: "vs-card", class: "vs-reply" },
      h("div", { id: "gap-chips", class: "gap-chips" }),
      h("div", { id: "vs-ai", class: "vs-line ai" }))));
  while (box.children.length > STREAM_TURNS) box.firstElementChild.remove();
  Iris.recall([]); // 开始聊了：漂着的旧 GAP 收起来，免得和对话叠在一起
  state.turnGap = false;
  state.lastReply = "";
  state.lastMarkers = [];
  captionReader.release();
  captionReader.follow();
}
function caption(who, ...nodes) {
  const box = $("#vs-captions");
  if (!$("#vs-ai")) newTurn();
  $(who === "you" ? "#vs-you" : "#vs-ai").replaceChildren(...nodes.filter((n) => n != null && n !== false && n !== ""));
  captionReader.follow();
}
function captionAi(reply, markers = [], { pending = state.sending, target = null } = {}) {
  if (!target || target === $("#vs-ai")) {
    state.lastReply = reply;
    state.lastMarkers = markers;
  }
  const display = replyDisplayText(reply, markers);
  const card = !!display && ((target ? target.closest('.vs-turn')?.querySelector('.vs-thumb') : state.cardTurn || state.turnGap)
    || markers.some((mk) => mk.kind === "gap" || mk.kind === "clip" || mk.kind === "play"));
  (target ? target.closest('.vs-reply') : $("#vs-card"))?.classList.toggle("card", card);
  const nodes = [...(display ? [h("div", { class: "md" }, ...renderReply(display))]
    : pending ? [h("span", { class: "typing", "aria-label": "Iris 在想" }, h("i"), h("i"), h("i"))] : [])];
  if (target) target.replaceChildren(...nodes);
  else caption("ai", ...nodes);
  const line = target || $("#vs-ai");
  if (line) line.markers = markers;
  if (line) line.dataset.raw = reply || "";
}
// 完成事件总是更新它自己的气泡；打断只停止播放，不能让保存好的回复永远转圈。
function finishCaptionTurn(turn, assistant, user = null) {
  if (!turn?.isConnected) return;
  if (user) {
    const line = turn.querySelector('.vs-line.you');
    const urls = user.image_urls?.length ? user.image_urls : user.image_url ? [user.image_url] : [];
    if (line) {
      line.replaceChildren(...[
        urls.length ? h('div', {class:'vs-thumbs'}, ...urls.map(src=>h('img',{class:'vs-thumb',src,alt:'截图'}))) : null,
        materialChips(user.materials),
        user.text ? h('span', {}, ...renderCorrected(user.text, user.correction)) : null,
      ].filter(Boolean));
      line.dataset.raw = user.text || '';
    }
    bindCaptionMessage(turn, user);
  }
  bindCaptionMessage(turn, assistant);
  turn.querySelector('.gap-chips')?.replaceChildren(...(assistant.markers||[]).filter(m=>m.kind==='gap').map(gapChip));
  const line = turn.querySelector('.vs-line.ai');
  if (line) captionAi(assistant.text, assistant.markers || [], {pending:false, target:line});
}
const youRaw = (text) => { if ($("#vs-you")) $("#vs-you").dataset.raw = text || ""; };
// 这一轮没回上来：Iris 那边的气泡里放“重试”，点了把这一轮撤掉、原样再发一次（不用再说一遍）
function failTurn(err, retry, ai = $("#vs-ai")) {
  if (!ai) return;
  const turn = ai.closest(".vs-turn");
  ai.closest(".vs-reply")?.classList.add("failed");
  ai.replaceChildren(h("button", { type: "button", class: "vs-retry", onclick: () => {
    if (state.sending) return toast("等 Iris 回答完再试");
    haptic("tick");
    turn.remove();
    retry();
  } }, h("span", {}, err instanceof TypeError ? "网络断了，没发出去" : "Iris 这次没回上来"), h("b", {}, "重试")));
  ai.dataset.raw = "";
}
// 第一次用（一句话都还没聊过）：Iris 先自我介绍一下怎么用。只显示，不存；聊过一次就之后会低频回顾
async function firstRunIntro() {
  if ($("#vs-captions .vs-turn") || PREVIEW_NEW_DAY) return;
  const days = await api("/api/days").catch(() => null);
  if (!days || days.length || $("#vs-captions .vs-turn")) return;
  newTurn();
  $("#vs-captions .vs-turn:last-child")?.classList.add("intro");
  captionAi(["嗨，我是 Iris，陪你练英语的。",
    "点右上角的电话按钮就能和我通话，中文英文夹着说都行；遇到不会说的，也可以打字、或者截图问我。",
    "你卡住的地方我会随手记下，每晚整理好放进 GAP 库——点左上角 ☰ 打开菜单就能看到。"].join("\n\n"));
}
// 隔了一阵回到 app（重新打开，或从后台切回来）：Iris 欢迎回来、提一下上次聊到哪。
// 今天还没聊过、刚离开没多久，服务器就不打招呼
async function welcomeBack() {
  if (!IRIS_OPENERS || state.awake || state.sending || PREVIEW_NEW_DAY) return;
  const res = await api(`/api/today/welcome${state.convId != null ? `?prefer=${state.convId}` : ""}`, { method: "POST" }).catch(() => null);
  if (!res?.message || state.awake || state.sending) return;
  newTurn();
  captionAi(res.message.text);
  bindCaptionMessage($("#vs-ai")?.closest(".vs-turn"), res.message);
}
let hiddenAt = 0, build = null;
api("/api/version").then((v) => (build = v.build)).catch(() => {});
document.addEventListener("visibilitychange", async () => {
  if (document.hidden) {
    exitArmedAt = null;
    hiddenAt = Date.now();
    if (!edgeRequest) cancelDictation();
    return;
  }
  const away = hiddenAt ? Date.now() - hiddenAt : 0;
  hiddenAt = 0;
  // A foreground screenshot handoff must survive returning from another app.
  if (edgeRequest?.preparing) return;
  const edgePending = await irisPlugin()?.edgePending?.().catch(() => null);
  if (edgePending?.pending) return;
  // 部署了新版：没在说话、没在打字时直接刷新（刷新后今天的对话照样铺回来）
  const v = await api("/api/version").catch(() => null);
  if (v && build && v.build !== build && !hc.messageRefs.length && !hc.callRefs.length && !hc.take && !state.awake && !state.sending && !document.body.classList.contains("composing") && !$("#hc-input").value.trim())
    return location.reload();
  if (away > 60 * 60 * 1000) loadToday().catch(() => {}); // 过了凌晨 4 点就换成新的一天；不再插“欢迎回来”
  setTimeout(maybeShowRelease, 800);
});

// 看大图（static/lightbox.js）：对话里的截图、输入框上方待发的截图，点一下从原处放大
document.addEventListener("click", (e) => {
  const img = e.target.closest(".vs-thumb, .msg > img, .hc-ref img");
  if (!img) return;
  e.stopPropagation();
  openLightbox(img.currentSrc || img.src, img);
}, true);

// 打开 app：把今天的对话铺回首页
function renderStream(messages) {
  $("#vs-captions").replaceChildren();
  let hasAi = true;
  for (const m of messages.filter((x) => x.role === "user" || x.role === "assistant").slice(-STREAM_TURNS * 2)) {
    if (m.role === "user" || hasAi) {
      newTurn();
      hasAi = false;
    }
    if (m.role === "user") {
      const urls = m.image_urls?.length ? m.image_urls : m.image_url ? [m.image_url] : [];
      state.cardTurn = urls.length > 0;
      caption("you", urls.length ? h("div", { class: "vs-thumbs" }, ...urls.map((u) => h("img", { class: "vs-thumb", src: u, alt: "截图" }))) : null,
        materialChips(m.materials), m.text ? h("span", {}, ...renderCorrected(m.text, m.correction)) : null);
      youRaw(m.text);
    } else {
      (m.markers || []).filter((mk) => mk.kind === "gap").forEach(addGapChip);
      captionAi(m.text, m.markers || []);
      hasAi = true;
    }
    bindCaptionMessage($("#vs-ai")?.closest(".vs-turn"), m);
  }
  state.cardTurn = false;
  streamToBottom();
}
function bindCaptionMessage(turn, message) {
  const line = turn?.querySelector(message.role === "user" ? ".vs-line.you" : ".vs-line.ai");
  if (!line || !message.id) return;
  line.dataset.messageId = message.id;
  line.dataset.messageRevision = message.revision || 0;
  line.dataset.role = message.role;
  line.dataset.audioUrl = message.audio_url || '';
}
// Tap reveals whole-message tools; holding is left to native text selection.
let messageTools=null, messageTap=null, messagePlayback=null;
const messageSelector='#vs-captions .vs-line.you, #vs-captions .vs-reply, #messages .msg, #day-view .msg';
const toolIcons={
  speak:'<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15 8a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/>',
  copy:'<rect x="4" y="7" width="12" height="14" rx="3"/><path d="M8 7V6a3 3 0 0 1 3-3h6a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3h-1"/>',
  edit:'<path d="m14 5 5 5M4 20l5-1L20 8a2 2 0 0 0-5-5L4 14z"/>',
  more:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  stop:'<rect x="6" y="6" width="12" height="12" rx="2"/>',
  check:'<path d="m5 12 4 4L19 6"/>',
  practice:'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  slow:'<path d="M3 12a9 9 0 1 0 9-9"/><path d="M12 7v5l3 2"/><path d="M3 4v4h4"/>',
  trash:'<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
  card:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  clip:'<path d="M7 4.5v15l12-7.5z"/>'
};
function toolIcon(button,key,label){
  button.innerHTML=`<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${toolIcons[key]}</svg>`;
  button.append(h('span',{},label));
  button.setAttribute('aria-label',label);button.title=label;
}
function closeMessageTools(){
  if(!messageTools)return false;
  const bubble=messageTools.bubble;
  if(bubble?.isConnected)(bubble.closest('#vs-captions')?captionReader:messageReader).hold(bubble);
  messageTools.remove();messageTools=null;return true;
}
function refreshMessageReadButton(){
  if(messageTools?.readButton)toolIcon(messageTools.readButton,
    messagePlayback?.key===messageTools.readKey?'stop':'speak',
    messagePlayback?.key===messageTools.readKey?'停止':'播放');
}
function showMessageTools(bubble){
  const line=bubble.matches('.vs-reply')?bubble.querySelector('.vs-line.ai'):bubble;
  if(!line||line.classList.contains('editing-message'))return;
  const raw=line.dataset.raw||'',id=+line.dataset.messageId;
  const key=id?`message:${id}`:line;
  const mine=line.dataset.role==='user'||line.classList.contains('you');
  if(!raw&&!id)return;
  closeMessageTools();
  // 点一下消息：下面滑出一排按钮（跟着消息走，不盖住别的内容）；再点一下或点别处收回
  const bar=h('div',{class:`message-tools${mine?' mine':''}`,role:'toolbar','aria-label':'消息操作'});
  messageTools=bar;
  bar.messageLine=line;bar.bubble=bubble;
  const button=(icon,label,run)=>{
    const btn=h('button',{type:'button',onclick:run});toolIcon(btn,icon,label);bar.append(btn);return btn;
  };
  const copy=()=>button('copy','复制',async e=>{
    const btn=e.currentTarget;
    try{const latest=line.dataset.raw||raw;await navigator.clipboard.writeText(mine?latest:stripMarkdown(latest));toolIcon(btn,'check','已复制');setTimeout(()=>{if(btn.isConnected)toolIcon(btn,'copy','复制');},1200);}
    catch{toast('复制失败');}
  });
  if(!mine)for(const mk of clipsOf(line.markers))button('clip',clipLabel(mk),()=>playClip(mk));
  if(!mine){
    const btn=button('speak','播放',async()=>{
      if(messagePlayback?.key===key){messagePlayback=null;stopReading();stopPlayback();++speech.turn;refreshMessageReadButton();return;}
      const playback={id,key};messagePlayback=playback;refreshMessageReadButton();
      try{
        if(state.status.unified_audio){
          if(line.dataset.audioUrl)await replayMessage({audio_url:line.dataset.audioUrl});
          else await readAloud(line.dataset.raw||raw); // 打字的回答没有原声：TTS 朗读
        }else await readAloud(line.dataset.raw||raw);
      }catch{toast('朗读失败');}
      finally{if(messagePlayback===playback){messagePlayback=null;refreshMessageReadButton();}}
    });
    bar.readButton=btn;bar.readKey=key;refreshMessageReadButton();
    btn.disabled=!raw;
    const slow=button('slow','慢速',async()=>{
      try{await replayMessage({audio_url:state.status.unified_audio?line.dataset.audioUrl||null:null,text:line.dataset.raw||raw},.75);}
      catch{toast('播放失败');}
    });
    slow.disabled=!raw;
    copy();
  }else{
    const en=window.Practice?.fromUser(line)?.text;
    if(en){
      button('speak','播放',()=>speakEnglish(en,1));
      button('slow','慢速',()=>speakEnglish(en,.75));
    }
    copy();
    const btn=button('edit','编辑',()=>{closeMessageTools();rewriteMessage(id,line);});
    btn.disabled=!id||state.sending;
  }
  if(state.status.practice&&window.Practice){
    const target=mine?Practice.fromUser(line):Practice.fromReply(
      stripMarkdown(splitExtra(replyDisplayText(line.dataset.raw||raw))[0]),state.status.unified_audio?line.dataset.audioUrl||null:null);
    if(target)button('practice','练这句',()=>{
      closeMessageTools();
      if(state.awake)sleepIris();
      stopPlayback();
      Practice.open(target);
    });
  }
  const trash=button('trash','删除',async()=>{
    const ok=await chooseDialog('这条消息会移入垃圾箱，七天内可以在设置里恢复。',
      [{label:'取消',value:false},{label:'移入垃圾箱',value:true,class:'danger'}],{title:'删除这条消息？'});
    if(!ok)return;
    closeMessageTools();trashMessage(id);
  });
  trash.disabled=!id;
  // 消息停在原来的位置不动，按钮往下长出来；按钮被底下挡住时，才往上挪刚好露出它
  const reader=bubble.closest('#vs-captions')?captionReader:messageReader;
  reader.hold(bubble);
  bubble.after(bar);
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    if(!bar.isConnected)return;
    const box=bubble.closest('#vs-captions'),limit=box?box.getBoundingClientRect().bottom:innerHeight-($('#composer')?.offsetHeight||0);
    const r=bar.getBoundingClientRect();
    if(r.bottom>limit-14){(box||document.scrollingElement).scrollTop+=r.bottom-limit+14;reader.hold(bubble);}
  }));
}
document.addEventListener('pointerdown',e=>{
  messageTap={x:e.clientX,y:e.clientY,at:performance.now(),moved:false};
  const pressed=e.target.closest(messageSelector);
  if(pressed&&pressed!==messageTools?.bubble)closeMessageTools(); // 按的是同一条：留给 click 收起
},{passive:true});
document.addEventListener('pointermove',e=>{if(messageTap&&Math.hypot(e.clientX-messageTap.x,e.clientY-messageTap.y)>8)messageTap.moved=true;},{passive:true});
document.addEventListener('pointercancel',()=>{if(messageTap)messageTap.moved=true;});
document.addEventListener('click',e=>{
  if(e.target.closest('.message-tools,.message-menu-layer'))return;
  const bubble=e.target.closest(messageSelector);
  const again=bubble&&messageTools?.bubble===bubble;
  closeMessageTools();
  if(again)return;
  if(!bubble||e.target.closest('button,a,audio,video,img,input,textarea,summary,.editing-message')||!window.getSelection()?.isCollapsed)return;
  if(e.detail!==0&&messageTap&&(messageTap.moved||performance.now()-messageTap.at>450))return;
  showMessageTools(bubble);
});
document.addEventListener('selectionchange',()=>{
  if(!window.getSelection()?.isCollapsed){closeMessageTools();if(nav.drag){nav.drag=null;navGo();}}
});
document.addEventListener('selectstart',e=>{
  const msg=e.target.parentElement?.closest(messageSelector)||e.target.closest?.(messageSelector);
  if(msg){
    if (nav.drag?.axis === "x") { e.preventDefault(); return; }
    if(nav.drag){nav.drag=null;navGo();}
    if(msg!==messageTools?.bubble)closeMessageTools(); // 同一条：真选中了文字时由 selectionchange 收起
  }
});
document.addEventListener('click',e=>{
  const summary=e.target.closest('details.extra > summary');
  if(!summary)return;
  const msg=summary.closest('.vs-reply, .msg');
  if(msg)(msg.closest('#vs-captions')?captionReader:messageReader).hold(msg);
},true);
// 按钮排在消息下面、跟着一起滚，滚动和键盘弹起都不用收起
addEventListener('blur',closeMessageTools);
window.visualViewport?.addEventListener('resize',closeMessageTools);

let activeRewrite=null, rewriteOpenSequence=0;
async function rewriteMessage(id, target=null) {
  if(state.sending)return toast('请等当前回答结束');
  const sequence=++rewriteOpenSequence;
  let original;
  try { original=await api(`/api/messages/${id}/rewrite`); }
  catch(err){return toast(err.message,4000);}
  if(sequence!==rewriteOpenSequence||state.sending)return;
  target=target?.isConnected?target:[...document.querySelectorAll(`[data-message-id="${id}"]`)].find(el=>el.getClientRects().length);
  if(!target)return;
  activeRewrite?.cancel();
  if(hf.on)hfStop();
  stopPlayback();
  const saved=[...target.childNodes];
  const restore=()=>{target.replaceChildren(...saved);target.classList.remove('editing-message');if(activeRewrite?.target===target)activeRewrite=null;};
  const input=h('textarea',{class:'rewrite-input','aria-label':'修改后的问题',rows:1,maxlength:20000});
  input.value=original.text;
  const status=h('p',{class:'rewrite-error hidden',role:'status'});
  const cancel=h('button',{type:'button',onclick:restore},'取消');
  const submit=h('button',{type:'button',class:'rewrite-send'},'发送');
  submit.onclick=async()=>{
    const text=input.value.trim();if(!text)return input.focus();
    if(state.sending)return;
    submit.disabled=true;cancel.disabled=true;input.disabled=true;setSending(true);
    submit.textContent='发送中…';status.classList.add('hidden');
    try {
      const pair=await api(`/api/messages/${id}/rewrite`,jsonBody('POST',{text,expected_text:original.text,revision:original.revision||0}));
      restore();
      for(const message of [pair.user,pair.assistant]) {
        for(const line of document.querySelectorAll(`[data-message-id="${message.id}"]`)) {
          line.dataset.messageRevision=message.revision||0;
          line.dataset.audioUrl=message.audio_url||'';
          if(line.matches('.msg'))line.replaceWith(buildMessage(message));
          else if(line.matches('.vs-line.you')) {
            const thumbs=line.querySelector('.vs-thumbs'),chips=line.querySelector('.mat-chips');
            line.replaceChildren(...[thumbs,chips,h('span',{},...renderCorrected(message.text,message.correction))].filter(Boolean));
            line.dataset.raw=message.text;
          } else if(line.matches('.vs-line.ai')) {
            const gaps=(message.markers||[]).filter(m=>m.kind==='gap');
            line.closest('.vs-reply')?.querySelector('.gap-chips')?.replaceChildren(...gaps.map(gapChip));
            if(line===$('#vs-ai'))state.turnGap=!!gaps.length;
            captionAi(message.text,message.markers||[],{pending:false,target:line});
          }
        }
      }
      state.pending=true;
      loadDrawerHistory();toast('已原位替换，旧纠错和学习证据已作废');
    } catch(err) {
      status.textContent=err.message;status.classList.remove('hidden');
    } finally {submit.disabled=false;cancel.disabled=false;input.disabled=false;submit.textContent='发送';setSending(false);}
  };
  activeRewrite={target,cancel:restore};
  target.classList.add('editing-message');
  target.replaceChildren(input,status,h('div',{class:'rewrite-actions'},cancel,submit));
  const grow=()=>{input.style.height='auto';input.style.height=Math.min(input.scrollHeight,Math.max(120,innerHeight*.4))+'px';};
  input.addEventListener('input',grow);
  input.addEventListener('keydown',e=>{if(e.key==='Escape'&&!e.isComposing&&!state.sending){e.preventDefault();restore();}});
  grow();
  input.focus({preventScroll:true});
  input.setSelectionRange(input.value.length,input.value.length);
}

async function trashMessage(id) {
  try {
    await api(`/api/messages/${id}/trash`, { method: "POST" });
    liveVoice.messageDeleted(id);
    for(const item of liveTurns.values()){
      if(item.user?.id!==id)continue;
      item.deleted=true;
      if(!item.done){item.aiEl.remove();const ai=item.homeTurn?.querySelector('.vs-line.ai');if(ai)captionAi('',[],{pending:false,target:ai});}
      item.done=true;
      if(item.turn===speech.turn){stopPlayback();liveBusyTurn=null;setVoiceBusy(false);hfListen();}
    }
    if(messagePlayback?.id===id){messagePlayback=null;stopReading();stopPlayback();++speech.turn;}
    for (const line of document.querySelectorAll(`[data-message-id="${id}"]`)) {
      const turn = line.closest('.vs-turn');
      (line.matches('.vs-line.ai') ? line.closest('.vs-reply') : line).remove();
      if (turn && !turn.querySelector('[data-message-id]') && !turn.textContent.trim()) turn.remove();
    }
    toast("已移入垃圾箱，七天内可在设置中恢复");
    loadDrawerHistory();
  } catch (err) { toast(err.message, 4000); }
}

// Keep a visible message anchored while reading; only follow if the reader was at the end.
// Installed only by the authenticated developer app.js, not the frozen bundle.
function readingPosition(box, selector, home) {
  let following=true, anchor=null, offset=0, top=0, height=0, viewport=0, frame=0, unread=false;
  let held=false, frozen=null;
  let userUntil=0, pointer=null;
  const surface=home ? box : document.scrollingElement;
  const button=h('button',{type:'button',class:'chat-latest hidden'},'有新回复 ↓');
  (home ? $('#home') : document.body).append(button);
  const visible=()=>currentPage===(home?'home':'chat');
  const edge=()=>home?box.getBoundingClientRect().top:0;
  const size=()=>home?box.clientHeight:window.innerHeight;
  const atEnd=()=>surface.scrollHeight-surface.scrollTop-size()<65;
  const show=()=>{
    button.classList.toggle('hidden',!visible()||following||!unread);
    if(!home)button.style.bottom=`${Math.max(20,innerHeight-$('#composer').getBoundingClientRect().top+12)}px`;
  };
  function remember() {
    top=surface.scrollTop;height=surface.scrollHeight;viewport=size();
    const y=edge();anchor=[...box.querySelectorAll(selector)].find(el=>el.getBoundingClientRect().bottom>y+1)||null;
    offset=anchor ? anchor.getBoundingClientRect().top-y : 0;
  }
  function update() {
    frame=0;if(!visible()) {show();return;}
    // 区域变矮了（弹出输入法）：之前看到最后的，继续看到最后；点消息时定住的那段上边距只对原来的高度有效，收掉
    // （定住上边距 = 内容原本不满一屏、全都看得见，也算看到最后）
    const shrank=viewport&&size()<viewport-1, wasAtEnd=height-top-viewport<65||!!frozen;
    if(shrank&&frozen){frozen.style.marginTop='';frozen=null;}
    if(following||(shrank&&wasAtEnd)) surface.scrollTop=surface.scrollHeight;
    else if(anchor?.isConnected) surface.scrollTop+=anchor.getBoundingClientRect().top-edge()-offset;
    else surface.scrollTop=top;
    remember();show();
  }
  function schedule() { if(!frame)frame=requestAnimationFrame(update); }
  function userScroll(direction) {
    if(!visible())return;
    userUntil=performance.now()+1000;
    if(direction<0 || !atEnd())following=false;
    remember();
  }
  (home?box:window).addEventListener('wheel',e=>userScroll(e.deltaY),{passive:true});
  box.addEventListener('pointerdown',e=>{pointer={id:e.pointerId,x:e.clientX,y:e.clientY};},{passive:true});
  window.addEventListener('pointermove',e=>{
    if(pointer?.id!==e.pointerId)return;
    const dy=pointer.y-e.clientY;
    if(Math.abs(dy)>8 && Math.abs(dy)>Math.abs(e.clientX-pointer.x)){userScroll(dy);pointer.y=e.clientY;pointer.x=e.clientX;}
  },{passive:true});
  for(const type of ['pointerup','pointercancel'])window.addEventListener(type,()=>{pointer=null;});
  (home?box:window).addEventListener('scroll',()=>{
    if(!visible())return;
    // A layout-induced scroll is not a request to follow the conversation.
    if(performance.now()>userUntil && (height!==surface.scrollHeight||viewport!==size())){schedule();return;}
    if(Math.abs(surface.scrollTop-top)>.5){following=atEnd();if(following)unread=false;remember();show();}
  },{passive:true});
  const resize=new ResizeObserver(schedule);
  resize.observe(box);
  if(!home)resize.observe($('#composer'));
  let observed=new Set();
  function watchChildren() {
    const children=new Set(box.children);
    for(const child of observed)if(!children.has(child))resize.unobserve(child);
    for(const child of children)if(!observed.has(child))resize.observe(child);
    observed=children;
  }
  new MutationObserver(()=>{watchChildren();if(!following&&!held)unread=true;schedule();}).observe(box,{childList:true,subtree:true,characterData:true});
  box.addEventListener('load',schedule,true);
  window.addEventListener('resize',schedule);
  button.onclick=()=>{following=true;unread=false;update();};
  watchChildren();remember();
  return {
    follow() { schedule(); },
    // 展开拓展、滑出按钮时：这条消息停在原地，新长出来的内容往下排（不跟着跳到最底下）
    hold(el) {
      if (!el?.isConnected || !visible()) return;
      following = false; unread = false; held = true;
      // 首页内容还不满一屏时是贴着底排的（第一轮 margin-top: auto），往下长会把上面顶上去：先把那段空白定住
      if (home && !frozen && surface.scrollHeight <= surface.clientHeight + 1) {
        const first = box.querySelector('.vs-turn');
        if (first) {
          const pad = parseFloat(getComputedStyle(box).paddingTop) || 0;
          first.style.marginTop = `${Math.max(0, first.getBoundingClientRect().top - box.getBoundingClientRect().top - pad)}px`;
          frozen = first;
        }
      }
      anchor = el; offset = el.getBoundingClientRect().top - edge();
      top = surface.scrollTop; height = surface.scrollHeight; viewport = size();
      show();
    },
    // 新的一轮开始了：刚才因为看某条消息而停住的，回到跟着最新的走
    release() {
      if (frozen) { frozen.style.marginTop = ''; frozen = null; }
      if (!held) return;
      held = false; following = true; unread = false; anchor = null;
      schedule();
    },
    // 从下一层返回：回到离开时的位置，不再跟着最新的走
    restore(y) {
      if (frozen) { frozen.style.marginTop = ''; frozen = null; }
      held = false; following = false; unread = false;
      surface.scrollTop = y;
      remember(); show();
    },
    reset(target = null) {
      if (frozen) { frozen.style.marginTop = ''; frozen = null; }
      held = false;
      following = !target;
      unread = false;
      anchor = null;
      if (target) {
        target.scrollIntoView({ block: "center", behavior: "instant" });
        remember();
      }
      schedule();
    },
  };
}
const readingStyle=document.createElement('style');
readingStyle.textContent=`#vs-captions,#messages{overflow-anchor:none}
.chat-latest{position:fixed;right:22px;bottom:110px;z-index:45;border:1px solid var(--border);border-radius:22px;padding:10px 16px;background:var(--card);color:var(--text);box-shadow:0 3px 16px #0002;cursor:pointer}
#home>.chat-latest{position:absolute;bottom:calc(var(--bar-bottom) + var(--bar-h,58px) + 20px);background:var(--iris-card);color:var(--iris-fg);border-color:var(--iris-line)}
body:not(.on-chat)> .chat-latest{display:none}`;
document.head.append(readingStyle);
const captionReader=readingPosition($('#vs-captions'),'.vs-turn',true);
const messageReader=readingPosition($('#messages'),'.msg',false);
// Boundary feedback is visual only: it never changes the saved scroll position.
function boundaryBounce(box, home, pageName=home?'home':'chat') {
  const surface=home?box:document.scrollingElement;
  let touch=null,offset=0,timer=0;
  const enabled=()=>currentPage===pageName&&!box.classList.contains('hidden')&&!matchMedia('(prefers-reduced-motion: reduce)').matches;
  const boundary=dy=>dy>0?surface.scrollTop<=1:surface.scrollTop+ (home?box.clientHeight:innerHeight)>=surface.scrollHeight-1;
  const paint=value=>{offset=value;box.style.translate=`0 ${value}px`;};
  const release=()=>{
    touch=null;clearTimeout(timer);box.style.transition='translate 360ms cubic-bezier(.22,.75,.25,1)';paint(0);
    timer=setTimeout(()=>{box.style.removeProperty('translate');box.style.removeProperty('transition');},370);
  };
  box.addEventListener('touchstart',e=>{
    if(!enabled()||e.touches.length!==1||e.target.closest('button,a,input,textarea,audio'))return;
    clearTimeout(timer);box.style.transition='none';
    touch={x:e.touches[0].clientX,y:e.touches[0].clientY,last:e.touches[0].clientY};
  },{passive:true});
  box.addEventListener('touchmove',e=>{
    if(!touch||!enabled()||e.touches.length!==1)return;
    const p=e.touches[0],dy=p.clientY-touch.last;
    if(Math.abs(p.clientY-touch.y)<8||Math.abs(p.clientX-touch.x)>Math.abs(p.clientY-touch.y))return;
    if(boundary(dy)||offset){
      if(e.cancelable)e.preventDefault();
      paint(Math.max(-32,Math.min(32,offset+dy*.23)));
    }
    touch.last=p.clientY;
  },{passive:false});
  for(const type of ['touchend','touchcancel'])box.addEventListener(type,release,{passive:true});
  box.addEventListener('wheel',e=>{
    if(!enabled()||!boundary(-e.deltaY)||Math.abs(e.deltaX)>Math.abs(e.deltaY))return;
    clearTimeout(timer);box.style.transition='translate 120ms ease-out';
    paint(Math.sign(-e.deltaY)*Math.min(16,Math.abs(e.deltaY)*.12));timer=setTimeout(release,100);
  },{passive:true});
  window.addEventListener('blur',release);
}
readingStyle.textContent+=`#vs-captions .vs-line.you,#vs-captions .vs-line.you *,#vs-captions .vs-reply,#vs-captions .vs-reply *,#messages .msg,#messages .msg *,#day-view .msg,#day-view .msg *{user-select:text;-webkit-user-select:text;-webkit-touch-callout:default}
#vs-captions{gap:42px;padding-bottom:52px}.vs-turn{gap:42px}#messages .msg,#day-view .msg{margin-bottom:32px}
.message-tools{align-self:flex-start;width:fit-content;display:flex;gap:0;padding:4px;margin-top:-2px;border-radius:18px;pointer-events:auto;color:var(--iris-muted,var(--muted));
  background:var(--iris-card,var(--card));border:1px solid var(--iris-line,var(--border));
  animation:message-tools-in 180ms cubic-bezier(.2,.8,.2,1);max-width:100%;overflow-x:auto;scrollbar-width:none}
.message-tools.mine{align-self:flex-end;margin-left:auto}
.vs-turn>.message-tools{margin-top:-32px}
.message-tools button{display:flex;flex-direction:column;align-items:center;gap:3px;min-width:48px;padding:6px 8px;border:0;border-radius:12px;background:transparent;color:inherit;cursor:pointer;flex:none}
.message-tools button span{font-size:10.5px;line-height:1;white-space:nowrap}
.message-tools button svg{width:19px;height:19px}
.message-tools button:active{background:var(--border)}.message-tools button:disabled{opacity:.35}.message-tools button:focus-visible{outline:1px solid currentColor}@keyframes message-tools-in{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:none}}@media(prefers-reduced-motion:reduce){.message-tools{animation:none}}
.vs-line.you.editing-message,.msg.user.editing-message{box-sizing:border-box;width:100%;max-width:100%;text-align:left;border-radius:20px;white-space:normal;padding:14px 16px}
#vs-captions:has(.editing-message){mask-image:none;-webkit-mask-image:none}
#vs-captions .vs-line.editing-message textarea,#messages .msg.editing-message textarea,#day-view .msg.editing-message textarea{user-select:text;-webkit-user-select:text;-webkit-touch-callout:default;touch-action:auto}
.editing-message .rewrite-input{display:block;box-sizing:border-box;width:100%;min-height:2.8em;resize:none;padding:0;border:0;outline:0;border-radius:0;box-shadow:none;background:transparent;color:inherit;font:inherit;line-height:1.5;user-select:text;-webkit-user-select:text;touch-action:auto}
.rewrite-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:12px}.rewrite-actions button{border:1px solid color-mix(in srgb,currentColor 15%,transparent);border-radius:13px;padding:7px 13px;background:transparent;color:inherit;font:inherit;cursor:pointer}.rewrite-actions .rewrite-send{background:var(--text);color:var(--bg);border-color:transparent}.rewrite-actions button:disabled{opacity:.55}.rewrite-error{font-size:13px;margin:8px 0 0;color:inherit}#vs-captions{overscroll-behavior-y:contain}`;
boundaryBounce($('#vs-captions'),true);
boundaryBounce($('#messages'),false);
boundaryBounce($('#day-view'),false,'history');
function streamToBottom() { captionReader.reset(); }
// Android supplies --kb through native insets; use visualViewport only as a web fallback.
function syncChatKeyboard() {
  const view=window.visualViewport, home=$('#home');
  const nativeInset=parseFloat(document.documentElement.style.getPropertyValue('--kb'))||0;
  if(nativeInset>0){home.style.removeProperty('--kb');return;}
  const editing=document.activeElement?.matches('input,textarea');
  const inset=view&&editing&&view.scale===1?Math.max(0,innerHeight-view.height-view.offsetTop):0;
  if(inset>100)home.style.setProperty('--kb',`${inset}px`);else home.style.removeProperty('--kb');
}
window.visualViewport?.addEventListener('resize',syncChatKeyboard);
window.visualViewport?.addEventListener('scroll',syncChatKeyboard);
document.addEventListener('focusin',syncChatKeyboard);
document.addEventListener('focusout',()=>requestAnimationFrame(syncChatKeyboard));
new MutationObserver(syncChatKeyboard).observe(document.documentElement,{attributes:true,attributeFilter:['style']});
// 首页上你这一问：截图缩略图 + 文字
// @ 的资料：一排小标签（📄 标题），点了打开资料详情
function materialChips(mats) {
  if (!mats?.length) return null;
  return h("div", { class: "mat-chips" }, ...mats.map((m) => h("button", { type: "button", class: "mat-chip",
    disabled: m.kind ? null : "", onclick: (e) => { e.stopPropagation(); if (m.kind) openMaterial(m.id); } },
    h("span", { "aria-hidden": "true" }, MAT_ICON[m.kind] || "📄"), h("span", { class: "mat-chip-title" }, m.title))));
}
function captionYou(text, files = [], mats = []) {
  newTurn();
  state.cardTurn = files.length > 0;
  caption("you", thumbsOf(files), materialChips(mats), text ? h("span", {}, text) : null);
  youRaw(text);
}
const thumbsOf = (files) => (files.length
  ? h("div", { class: "vs-thumbs" }, ...files.map((f) => h("img", { class: "vs-thumb", src: URL.createObjectURL(f), alt: "截图" })))
  : null);


// Iris 回复里的暗号：[确认结束?]（你说先这样、晚安）说完话就睡；[复习:编号] 浮出卡片；[播放:编号] 播放原音
function handleMarker(ev, turn) {
  if (turn <= speech.muted) return;
  if (ev.kind === "confirm_end") playbackIdle().then(() => turn === speech.turn && turn > speech.muted && sleepIris());
  else if (ev.kind === "play") playGapAudio(ev.gap_id, turn, ev.ordered === true);
  // 精听：放资料原声的一段（说完话再放）；[继续] 从停下的地方接着放
  else if (ev.kind === "clip" && Listen.audioUrl()) enqueueSpeech({ url: Listen.audioUrl(), start: ev.start, end: ev.end, rate: ev.rate, ordered: ev.ordered === true }, turn);
  else if (ev.kind === "resume") enqueueSpeech({ resume: true, ordered: ev.ordered === true }, turn);
  else if (ev.kind === "close_listen") enqueueSpeech({ closeListen: true, ordered: ev.ordered === true }, turn); // 听完了：回顾完收起进度条
  else if (ev.kind === "listen_mini") Listen.collapse(); // 先不听了：缩成一条
  else if (ev.kind === "listen_open") Listen.reopen(ev.material_id); // 接着听 / 打开以前听过的
  else if (ev.kind === "gap") addGapChip(ev);
}

// Iris 当场标出的学习点：首页出个“已记”小标签（只是候选，每晚 4 点整理时以对话为准）
function gapChip(mk) {
  const el = h("div", { class: "gap-chip" }, h("span", { class: "gc-cat" }, mk.category), h("span", { class: "gc-text" }, mk.text));
  el.mk = mk;
  return el;
}
function addGapChip(mk) {
  if (!$("#gap-chips")) newTurn();
  const box = $("#gap-chips");
  if (!state.turnGap) {
    state.turnGap = true;
    if (state.lastReply) captionAi(state.lastReply, state.lastMarkers);
  }
  if ([...box.children].some((c) => c.dataset.key === mk.category + mk.text)) return;
  const chip = gapChip(mk);
  chip.dataset.key = mk.category + mk.text;
  box.append(chip);
}
function gapChipRow(markers) {
  const gaps = (markers || []).filter((mk) => mk.kind === "gap");
  return gaps.length ? h("div", { class: "gap-chips" }, ...gaps.map(gapChip)) : "";
}
// 点标签：GAP 库里已经有就打开；还没有就说今晚整理进去
async function openGapChip(mk) {
  const key = mk.text.toLowerCase();
  const gaps = await api(`/api/gaps?category=${encodeURIComponent(mk.category)}`).catch(() => []);
  const hit = gaps.find((g) => g.unit.display.toLowerCase() === key)
    || gaps.find((g) => g.unit.display.toLowerCase().includes(key));
  if (hit) return openGapDetail(hit.id);
  toast(mk.candidate ? `${mk.text} 是本轮学习点；是否加入复习，由后续整理判断。` : `已记下 ${mk.text}（${mk.category}），今晚 4 点整理进 GAP 库`, 3500);
}

async function playGapAudio(id, turn, ordered = false) {
  if (turn <= speech.muted) return;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 15000);
  // 先占位置，慢请求也不能让后一句抢到原声前面。
  const item = { pending: true, ordered, cancel: () => { clearTimeout(timer); ctrl.abort(); } };
  enqueueSpeech(item, turn);
  try {
    const card = await api(`/api/gaps/${id}/card`, { signal: ctrl.signal });
    if (!card?.audio_url) throw new Error("没有原声");
    item.url = card.audio_url;
  } catch {
    item.skip = true;
    if (turn > speech.muted) toast("这条 GAP 的原声暂时无法播放，可以稍后重试", 4000);
  } finally {
    clearTimeout(timer);
    item.pending = false;
    pumpSpeech();
  }
}

function openGapDetail(gapId) {
  $("#gap-search").value = "";
  gapState.category = "";
  gapState.pending = gapId;
  showPage("gaps");
}

// ---------- 语音对话：免按键模式 ----------

// 麦克风一直开着，按音量判断：开口 → 录，停顿约 1 秒 → 自动发送；AI 说话时开口会打断它
const SILENCE_MS = 1000;
const hf = { on: false, state: "off", floor: 0.01, preroll: [], chunks: [], voicedMs: 0, quietMs: 0, captureMs: 0, loud: 0 };
// 免按键的状态显示在全屏语音界面中间（voiceVisual）；麦克风按钮在开着时显示 ■，点一下结束
function hfUpdateButton() {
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
  hf.loud = hf.voicedMs = hf.quietMs = hf.captureMs = 0;
  hfSetState("listening");
  if(typeof resumeLiveAfterImage==='function')void resumeLiveAfterImage();
}

async function hfStart() {
  const intent = voiceIntent;
  hf.error='';hf.connecting=true;liveCompat=false;liveImagePending=false;voiceVisual();
  unlockAudio();
  stopPlayback();
  try {
    await openLiveVoice(intent);
    if(intent!==voiceIntent||hf.error){liveVoice?.close();hf.connecting=false;return;}
  } catch(err){hf.connecting=false;liveVoiceError(err.message||'语音连接失败');return;}
  if (nativeMic) {
    try {
      const info = await nativeMic.start();
      if (!info || intent !== voiceIntent) { liveVoice?.close(); hf.connecting=false; return; }
      hf.rate = info.rate;
    } catch (err) { liveVoice?.close();hf.connecting=false;if (intent === voiceIntent) liveVoiceError(err.message || "麦克风没能开启"); return; }
  } else {
    if (!(await startRecording(hfFrame))) {liveVoice?.close();hf.connecting=false;return;}
    if (intent !== voiceIntent) { liveVoice?.close(); hf.connecting=false; stopRecording(false); return; }
    hf.rate = recorder.ctx.sampleRate;
  }
  hf.on = true;
  hf.connecting=false;hf.lastFrameAt=Date.now();
  hf.floor = 0.01;
  hfListen();
  if (!nativeMic) keepAliveInApp(true);
  askForOverlay();
}

function hfStop(reason='通话已结束') {
  liveVoice?.close();hf.connecting=false;hf.recovering=false;
  if(liveBusyTurn!==null){liveBusyTurn=null;setVoiceBusy(false);}
  for(const item of liveTurns.values()) {
    if(item.done)continue;
    item.done=true;
    if(!item.user){item.userEl.remove();item.aiEl.remove();item.homeTurn?.remove();}
    else {
      item.aiEl.replaceChildren(h('span',{class:'muted'},reason));
      const line=item.homeTurn?.querySelector('.vs-line.ai');
      if(line)captionAi(reason,[],{pending:false,target:line});
    }
  }
  hf.on = false;
  hf.muted = false;
  hf.state = "off";
  if (nativeMic) nativeMic.stop().catch(() => {});
  else stopRecording(false);
  stopPlayback();
  hfUpdateButton();
  if (!nativeMic) keepAliveInApp(false);
}

const liveTurns = new Map();
let liveBusyTurn = null;
let liveCompat = false;
let liveImagePending = false, liveImageResume = null;
let liveConv = null;
let liveAudioTracker = null, liveAudioSequence = 0, liveAudioEnabled = false;
const liveAudioOffsets = new Map();
setInterval(()=>{
  liveAudioTracker?.poll();
  if(hf.on&&hf.semantic)livePlaybackState(liveAudible());
  if(pcm.audibleAt && pcm.ctx?.state==='running' && pcm.ctx.currentTime>=pcm.audibleAt.at){
    liveMetric('first_audio_played',pcm.audibleAt.turn);pcm.audibleAt=null;
  }
},150);
function liveAudible(){
  // Queue ownership is not sound: loading URLs and suspended AudioContexts must
  // leave short user answers enabled. Listen owns a separate media element.
  return (!player.paused&&!player.ended&&player.readyState>=3) ||
    !!(window.speechSynthesis?.speaking&&!window.speechSynthesis.paused) ||
    !!(pcm.ctx?.state==='running'&&[...pcm.sources].some(s=>pcm.ctx.currentTime>=s.voiceStart&&pcm.ctx.currentTime<s.voiceEnd)) ||
    !!Listen.audible?.();
}
function livePlaybackState(playing){
  if(!liveVoice?.ready||hf.playbackState===playing)return;
  hf.playbackSequence=(hf.playbackSequence||0)+1;
  if(liveVoice.playbackState({playing,sequence:hf.playbackSequence}))hf.playbackState=playing;
}
function liveMetric(stage,turn){
  const entry=[...liveTurns].find(([,value])=>value.turn===turn);
  if(!entry)return;
  const [id,item]=entry;item.metrics??=new Set();
  if(item.metrics.has(stage))return;item.metrics.add(stage);
  liveVoice?.metric({turn:id,stage});
}
const liveVoice = window.LiveVoice?.create({event: liveVoiceEvent, error: liveVoiceError});
const tutorPlayer = window.TutorPlayer?.create({
  stop(){stopPlayback();++speech.turn;},
  enqueue(item){enqueueSpeech(item,speech.turn);},
  ack(event){liveVoice.acknowledge(event);},
  wait(){pcm.streaming=false;setVoiceBusy(false);hfListen();},
  progress(cmd,ms){if(cmd.sentence_id){
    const end=(cmd.start_ms||0)+(cmd.duration_ms||0);
    liveVoice.playback({sentence_id:cmd.sentence_id,
      offset_ms:end?Math.min(ms,end):ms,sequence:++liveAudioSequence,ended:!!end&&ms>=end});}}
});

function liveVoiceError(message) {
  hfStop(message);
  hf.connecting=false;hf.error=message;setVoiceBusy(false);
  for(const item of liveTurns.values()) {
    if(item.done)continue;
    if(!item.user) { item.userEl.remove();item.homeTurn?.remove();item.aiEl.remove(); }
    else {
      item.aiEl.replaceChildren(h("span",{class:"muted"},message));
      const line=item.homeTurn?.querySelector('.vs-line.ai');
      if(line)captionAi(message,[],{pending:false,target:line});
    }
    item.done=true;
  }
  voiceVisual();toast(message,5000);
}

async function openLiveVoice(intent) {
  if(!state.status.realtime||!liveVoice||liveCompat)return false;
  if(hc.refs.length){liveImagePending=true;return false;}
  const convId=await ensureConversation();
  if(intent!==voiceIntent)return false;
  liveConv=convId;
  const url=new URL(`/api/conversations/${convId}/voice/live`,location.href);
  url.protocol=location.protocol==='https:'?'wss:':'ws:';
  if(state.status.account_id)url.searchParams.set('account',state.status.account_id);
  let deviceId;
  try { deviceId=localStorage.getItem('tutorDeviceId'); if(!deviceId){deviceId=crypto.randomUUID();localStorage.setItem('tutorDeviceId',deviceId);} }
  catch { deviceId=crypto.randomUUID(); }
  liveAudioSequence=0;
  return await liveVoice.start(url.href,{pos:Listen.pos(),listen:Listen.state(),device_id:deviceId});
}

async function resumeLiveAfterImage() {
  if(liveImageResume)return liveImageResume.promise;
  if(!liveImagePending||!hf.on||hf.muted||hc.refs.length||state.sending||hf.state==='capturing'
      ||!state.status.realtime||!liveVoice||liveVoice.active||liveCompat)return false;
  const request={intent:voiceIntent};liveImageResume=request;
  hf.connecting=true;voiceVisual();
  request.promise=(async()=>{
    try {
      const ready=await openLiveVoice(request.intent);
      if(request.intent!==voiceIntent||!hf.on)return false;
      if(ready){liveImagePending=false;hf.connecting=false;hfListen();}
      return ready;
    }catch(err){if(request.intent===voiceIntent)liveVoiceError(err.message||'实时语音恢复失败，请重新开启通话');return false;}
    finally{
      if(liveImageResume===request)liveImageResume=null;
      if(request.intent===voiceIntent){hf.connecting=false;voiceVisual();}
    }
  })();
  return request.promise;
}

function liveVoiceEvent(ev) {
  if(ev.type==='compatibility'){liveCompat=true;return;}
  if(ev.type==='ready'){
    liveAudioEnabled=!!ev.audio_control;liveAudioSequence=0;
    hf.materialsNote=!!ev.materials?.length;
    if(ev.materials_skipped?.length)callNotice(`有 ${ev.materials_skipped.length} 份资料太长，这通电话没带上`,3500);
    hf.semantic=!!ev.semantic_turns;hf.playbackState=null;hf.playbackSequence=0;
    if(ev.reconnected){hf.connecting=false;hf.recovering=false;hfListen();voiceVisual();callNotice('已重新连上');}
    return;
  }
  if(liveConv!==state.convId||!state.awake)return;
  if(ev.type==='interrupt'){
    if(Listen.playing())Listen.pause();
    stopPlayback();liveBusyTurn=null;setVoiceBusy(false);hfSetState('capturing');return;
  }
  if(ev.type==='reconnecting'){
    stopPlayback();liveBusyTurn=null;setVoiceBusy(false);hf.connecting=true;hf.recovering=true;
    for(const item of liveTurns.values()){
      if(item.done)continue;item.done=true;
      if(!item.user){item.userEl.remove();item.aiEl.remove();item.homeTurn?.remove();}
      else{item.aiEl.replaceChildren(h('span',{class:'muted'},'连接中断，这次回答已停止'));
        const line=item.homeTurn?.querySelector('.vs-line.ai');if(line)captionAi('连接中断，这次回答已停止',[],{pending:false,target:line});}
    }
    hfListen();voiceVisual();return;
  }
  if(ev.type==='tutor_recovery'){
    appendMessage({role:'assistant',text:ev.detail});toast(ev.detail,6000);return;
  }
  if(ev.type==='tutor_step'){
    const owner=liveTurns.get(ev.turn);
    if(owner && owner.turn===speech.turn && owner.turn>speech.muted){
      tutorPlayer?.receive(ev);owner.planActive=true;owner.turn=speech.turn;
    }
    return;
  }
  if(ev.type==='tutor_state'){
    const owner=liveTurns.get(ev.turn);
    if(!owner||!owner.planActive||owner.turn!==speech.turn||owner.turn<=speech.muted)return;
    owner.planActive=false;
    if(ev.status==='failed')toast(ev.detail||'这次播放没有完成，请重试',4000);
    if(ev.status==='completed'||ev.status==='failed'){setVoiceBusy(false);hfListen();}
    return;
  }
  if(ev.type==='speech_start') {
    for(const owner of liveTurns.values())owner.planActive=false;
    liveAudioTracker?.stop();liveAudioTracker=null;liveAudioOffsets.clear();
    if(Listen.playing())Listen.pause();
    liveVoice.context({pos:Listen.pos(),listen:Listen.state()});
    stopPlayback();
    const turn=++speech.turn;
    if(liveAudioEnabled)liveAudioTracker=window.TutorAudio.createTracker(
      e=>liveVoice.playback({...e,sequence:++liveAudioSequence}),()=>pcm.ctx?.currentTime||0);
    const userEl=appendMessage({role:'user',text:''});
    const heard=h('span',{class:'muted'},'正在输入…');userEl.append(heard);
    const aiEl=h('div',{class:'msg assistant'},h('span',{class:'muted'},'等待你说完'));
    $('#messages').append(aiEl);
    newTurn();state.cardTurn=false;caption('you',h('span',{class:'typing you','aria-label':'你在说'},h('i'),h('i'),h('i')));captionAi('');
    const homeTurn=$('#vs-ai')?.closest('.vs-turn');
    liveTurns.set(ev.turn,{turn,userEl,heard,aiEl,homeTurn,reply:'',user:null,done:false,intentRevision:ev.revision||0});
    if(liveTurns.size>40)for(const [key,value] of liveTurns){if(value.done){liveTurns.delete(key);break;}}
    liveBusyTurn=null;setVoiceBusy(false);hfSetState('capturing');scrollToBottom();return;
  }
  if(ev.type==='typed_start'){ // 通话中打字的这一句：服务器存好了，接下来和说出来的一轮一样显示回答
    for(const owner of liveTurns.values())owner.planActive=false;
    stopPlayback();
    const turn=++speech.turn;
    const userEl=appendMessage({role:'user',text:'',image_urls:ev.user?.image_urls||[],materials:ev.user?.materials||[]});
    const heard=h('span',{},ev.text);userEl.append(heard);
    if(ev.user){userEl.dataset.messageId=ev.user.id;userEl.dataset.role='user';userEl.dataset.raw=ev.text;}
    const aiEl=h('div',{class:'msg assistant'},h('span',{class:'muted'},'正在回答…'));
    $('#messages').append(aiEl);
    newTurn();state.cardTurn=false;caption('you',materialChips(ev.user?.materials),h('span',{},ev.text));captionAi('');
    const homeTurn=$('#vs-ai')?.closest('.vs-turn');
    if(ev.user)bindCaptionMessage(homeTurn,ev.user);
    liveTurns.set(ev.turn,{turn,userEl,heard,aiEl,homeTurn,reply:'',user:ev.user||null,done:false,intentRevision:0,typed:true});
    liveBusyTurn=ev.turn;setVoiceBusy(true);hfSetState('waiting');pcm.streaming=state.status.tts==='server';
    scrollToBottom();return;
  }
  const item=liveTurns.get(ev.turn);if(!item||item.deleted)return;
  const current=()=>item.turn===speech.turn&&item.turn>speech.muted;
  if(ev.type==='intent_admit'){
    liveVoice.intentAcknowledge({turn:ev.turn,revision:ev.revision,
      allowed:current()&&!item.done&&hf.on&&!hf.muted&&hf.state!=='capturing'&&ev.revision===item.intentRevision});
    return;
  }
  if(Number.isInteger(ev.revision)){
    if(ev.revision<(item.intentRevision||0))return;
    item.intentRevision=ev.revision;
  }
  if(ev.type==='intent_state'){
    if(current()){
      liveBusyTurn=ev.status==='preparing'?ev.turn:null;
      setVoiceBusy(ev.status==='preparing');
      hfSetState(ev.status==='waiting'||ev.status==='fallback'?'continuing':'waiting');
      item.aiEl.replaceChildren(h('span',{class:'muted'},ev.detail||'还在听，你可以接着说'));
    }
    return;
  }
  if(ev.type==='speech_resume'){
    if(current()){
      liveBusyTurn=null;setVoiceBusy(false);hfSetState('capturing');
      item.aiEl.replaceChildren(h('span',{class:'muted'},'还在听，你可以接着说'));
    }
    return;
  }
  if(ev.type==='input_preview'){
    if((!item.user||item.draft)&&ev.text){
      item.heard.textContent=ev.text;
      const line=item.homeTurn?.querySelector('.vs-line.you');
      if(line){line.replaceChildren(h('span',{},ev.text));line.dataset.raw=ev.text;}
    }
    return;
  }
  if(ev.type==='learning_note'){
    const msg=ev.assistant;
    if(!item.done||item.cancelled||!msg||item.assistantId!==msg.id)return;
    const existing=item.aiEl;
    if(existing?.isConnected&&Number(existing.dataset.messageId)===msg.id&&Number(existing.dataset.messageRevision||0)===(msg.revision||0)){
      const next=buildMessage(msg,{spoken:true});existing.replaceWith(next);item.aiEl=next;
    }
    const line=item.homeTurn?.querySelector('.vs-line.ai');
    if(line&&Number(line.dataset.messageId)===msg.id&&Number(line.dataset.messageRevision||0)===(msg.revision||0))finishCaptionTurn(item.homeTurn,msg);
    return;
  }
  if(item.done&&!['input_saved','transcript','correction'].includes(ev.type)&&!(ev.type==='cancelled'&&ev.input_pending===false)&&!(ev.type==='discard'&&!item.user))return;
  if(ev.type==='continuation_wait'){
    if(current()){hfSetState('continuing');setVoiceBusy(false);item.aiEl.replaceChildren(h('span',{class:'muted'},'还在听，你可以接着说'));}
  } else if(ev.type==='responding'){
    if(current()){hfSetState('waiting');setVoiceBusy(true);item.aiEl.replaceChildren(h('span',{class:'muted'},'正在回答…'));}
  } else if(ev.type==='speech_stop'){
    item.heard.textContent='正在识别…';item.aiEl.replaceChildren(h('span',{class:'muted'},'正在处理…'));
    if(current()){liveBusyTurn=ev.turn;hfSetState('waiting');setVoiceBusy(true);pcm.streaming=state.status.tts==='server';}
  } else if(ev.type==='input_saved'||ev.type==='transcript'||ev.type==='correction'){
    item.user=ev.user||item.user;
    item.draft=ev.type==='input_saved';
    if(item.user){item.userEl.dataset.messageId=item.user.id;item.userEl.dataset.role='user';item.userEl.dataset.raw=ev.text;}
    if(item.done&&item.user){
      const next=buildMessage(item.user);
      if(item.userEl.isConnected)item.userEl.replaceWith(next);
      else{
        const all=[...liveTurns.values()],after=all.slice(all.indexOf(item)+1).find(x=>x.userEl.isConnected);
        $('#messages').insertBefore(next,after?.userEl||null);
      }
      item.userEl=next;
      if(item.homeTurn){
        if(!item.homeTurn.isConnected){
          if(!current())for(const id of ['vs-you','vs-card','gap-chips','vs-ai'])item.homeTurn.querySelector('#'+id)?.removeAttribute('id');
          const all=[...liveTurns.values()],after=all.slice(all.indexOf(item)+1).find(x=>x.homeTurn?.isConnected);
          $('#vs-captions').insertBefore(item.homeTurn,after?.homeTurn||null);
        }
        item.homeTurn.hidden=false;
      }
      if(item.cancelled){const ai=item.homeTurn?.querySelector('.vs-line.ai');if(ai)captionAi(item.reply||'',[],{pending:false,target:ai});}
    }
    else item.heard.replaceChildren(...renderCorrected(ev.text,ev.correction||ev.user?.correction));
    const line=item.homeTurn?.querySelector('.vs-line.you');
    if(line){line.replaceChildren(...[line.querySelector('.mat-chips'),h('span',{},...renderCorrected(ev.text,ev.correction||ev.user?.correction))].filter(Boolean));line.dataset.raw=ev.text;}
    if(item.user)bindCaptionMessage(item.homeTurn,item.user);
    if(messageTools?.messageLine===line||messageTools?.messageLine===item.userEl)showMessageTools(messageTools.messageLine);
    if(current()&&ev.type==='transcript')Iris.say(ev.text);
  } else if(ev.type==='done'){
    if(liveBusyTurn===ev.turn){liveBusyTurn=null;setVoiceBusy(false);}
    item.done=true;item.user=ev.user;
    const user=buildMessage(ev.user);item.userEl.replaceWith(user);item.userEl=user;
    const ai=buildMessage(ev.assistant,{spoken:true});item.aiEl.replaceWith(ai);item.aiEl=ai;item.assistantId=ev.assistant.id;
    finishCaptionTurn(item.homeTurn,ev.assistant,ev.user);
    refreshTitleLater(state.convId);
    if(current()){
      pcm.streaming=false;setVoiceBusy(false);checkIdle();
      playbackIdle().then(()=>{if(current()&&hf.on&&hf.state!=='capturing')hfListen();});
    }
  } else if(ev.type==='holding'){
    item.done=true;item.aiEl.remove();
    const line=item.homeTurn?.querySelector('.vs-line.ai');if(line)captionAi('',[],{pending:false,target:line});
    if(liveBusyTurn===ev.turn)liveBusyTurn=null;
    if(current()){pcm.streaming=false;setVoiceBusy(false);hfListen();}
  } else if(ev.type==='discard'||ev.type==='cancelled'||ev.type==='turn_error'){
    if(liveBusyTurn===ev.turn){liveBusyTurn=null;setVoiceBusy(false);}
    item.done=true;item.cancelled=true;
    if(item.reply)item.aiEl.replaceChildren(...renderVoicePending(item.reply));else item.aiEl.remove();
    if(!item.user){
      if(ev.type==='discard'){item.userEl.remove();item.homeTurn?.remove();}
      else {
        const note=ev.type==='turn_error'||ev.input_pending===false?'这句未能转写，可以再说一次':'正在确认刚才的输入…';
        item.heard.textContent=note;
        const line=item.homeTurn?.querySelector('.vs-line.you');if(line)line.replaceChildren(h('span',{class:'muted'},note));
      }
    }
    else {const line=item.homeTurn?.querySelector('.vs-line.ai');if(line)captionAi(item.reply||'',[],{pending:false,target:line});}
    if(current()){stopPlayback();setVoiceBusy(false);hfListen();}
    // 自己点了静音或去打字而停下的那句：不提示（是你让它停的）
    const byUser=hf.userMuted||document.body.classList.contains('composing');
    if(ev.type==='discard'&&!byUser)callNotice('没听清，再说一次');
    if(ev.type==='turn_error'&&!byUser)callNotice(ev.detail||'这句没处理好，接着说就行',2800);
  } else if(current()){
    if(ev.type==='reply_delta'){
      item.reply+=ev.text;
      item.aiEl.replaceChildren(...renderVoicePending(item.reply));captionAi(item.reply);
    }else if(ev.type==='sentence'||ev.type==='extra'){
      item.reply+=(item.reply?'\n':'')+ev.text;
      item.aiEl.replaceChildren(...renderVoicePending(item.reply));captionAi(item.reply);
      if(ev.type==='sentence'&&state.status.tts!=='server')enqueueSpeech({text:stripMarkdown(ev.text)},item.turn);
    }else if(ev.type==='pcm')playPcm(ev.data,ev.rate,item.turn,ev.index);
    else if(ev.type==='sentence_audio'){
      if(ev.playback)enqueueSpeech({url:ev.url,rate:ev.rate,progress:ms=>liveVoice.playback({sentence_id:ev.sentence_id,
        offset_ms:Math.min(ms,ev.duration_ms),sequence:++liveAudioSequence,ended:ms>=ev.duration_ms})},item.turn);
      else liveAudioTracker?.register(ev.index,ev.sentence_id,ev.duration_ms);
    }
    else if(ev.type==='marker')handleMarker(ev,item.turn);
    else if(ev.type==='audio_fail')toast('这句没念出来',2500);
  }
}

function liveFrame(data) {
  const samples=downsample(data,hf.rate,16000),pcm16=new Int16Array(samples.length);
  for(let i=0;i<samples.length;i++)pcm16[i]=Math.max(-1,Math.min(1,samples[i]))*32767;
  liveVoice.frame(pcm16.buffer);
}

setInterval(()=>{
  if(hf.on&&!hf.muted&&!hf.focusPaused&&hf.lastFrameAt&&Date.now()-hf.lastFrameAt>8000)
    liveVoiceError('没有收到麦克风声音');
},1000);

// ---------- 主题：深色 / 浅色 / 跟随系统 ----------

// Iris 醒来的样子：雾里亮起一盏光（默认），或者雾凝成一团
const IRIS_STYLES = [["lamp", "雾中的光"], ["ball", "凝成一团"]];
const irisStyle = () => { try { return localStorage.getItem("irisStyle") || "lamp"; } catch { return "lamp"; } };
const systemLight = matchMedia("(prefers-color-scheme: light)");
const themeChoice = () => { try { return localStorage.getItem("theme") || "dark"; } catch { return "dark"; } };

function applyTheme(choice = themeChoice()) {
  document.documentElement.dataset.theme = choice;
  const light = choice === "light" || (choice === "system" && systemLight.matches);
  Iris.setTheme(light); // 意识流也换成对应的一套颜色
  $('meta[name="theme-color"]').content = light ? "#f6f2ee" : "#0e0c12";
  irisPlugin()?.barStyle?.({ dark: !light }).catch(() => {}); // App 里状态栏图标跟着换黑白
  const tt = $("#theme-toggle");
  tt.classList.toggle("is-light", light);
  tt.setAttribute("aria-label", light ? "切换到深色" : "切换到浅色");
}
// 功能栏左下角的太阳 / 月亮：一下在深浅之间换（以前“跟随系统”的，从眼下看到的那套换到另一套）。整页淡入淡出地换，不是一闪
$("#theme-toggle").addEventListener("click", () => {
  haptic("tick");
  const next = $("#theme-toggle").classList.contains("is-light") ? "dark" : "light";
  const go = () => setTheme(next);
  if (document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) document.startViewTransition(go);
  else go();
});
systemLight.addEventListener("change", () => themeChoice() === "system" && applyTheme());

function setTheme(choice) {
  try { localStorage.setItem("theme", choice); } catch {}
  applyTheme(choice);
}

// App 里：状态栏、底部导航条的高度由原生代码告诉网页，页面按它留白（像 ChatGPT 一样铺满全屏）
async function applyInsets() {
  const plugin = irisPlugin();
  if (!plugin?.insets) return;
  try {
    // 兼容 1.0.13，它曾在左边缘中段声明手势排除区。
    await plugin.setDrawerEdge?.({ enabled: false })?.catch(() => {});
    const { top, bottom, gestureLeft } = await plugin.insets();
    if (Number.isFinite(gestureLeft)) document.documentElement.style.setProperty("--system-gesture-left", `${gestureLeft}px`);
    document.documentElement.style.setProperty("--sat", `${top}px`);
    document.documentElement.style.setProperty("--sab", `${bottom}px`);
  } catch {}
}

// ---------- 安卓 App：边缘条与后台语音 ----------
const irisPlugin = () => window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.Iris;
let lastBubbleState = null;
let nativeMic = null;
let nativeEdgeSupported = false;

function bubbleState(st) {
  const plugin = irisPlugin();
  if (!plugin || st === lastBubbleState) return;
  lastBubbleState = st;
  plugin.setState({ state: st }).catch(() => {});
}

async function listenToBubble() {
  const plugin = irisPlugin();
  if (!plugin) return;
  const info = await plugin.appInfo().catch(() => ({}));
  nativeEdgeSupported = info.edgeAssistant === true;
  if (nativeEdgeSupported && window.EdgeVoice) {
    nativeMic = EdgeVoice.create({start: session => plugin.record({session,
      edgeId:edgeRequest?.intent===voiceIntent ? edgeRequest.id : 0}), stop: session => plugin.stopRecord({session}), frame: hfFrame});
    plugin.addListener("microphone", ({data, session}) => nativeMic.frame(data, session));
    plugin.addListener("microphoneError", ({error}) => { sleepIris(); toast(error || "录音已中断", 4000); });
  }
  plugin.addListener("bubble", ({ action }) => {
    if (action === "pause") pauseMic();
    else if (action === "resume") wakeIris();
    else if (action === "end") sleepIris();
  });
}

async function takeEdgeQuestion() {
  const plugin = irisPlugin();
  const question = await plugin.takeEdge().catch(() => null);
  if (!question?.id) return;
  if (question.id <= cancelledEdgeId) return;
  selectDockMode(state.status.unified_audio ? "message" : "call");
  const transaction = {id:question.id, cancelled:false, attachments:hc.refs, previous:hc.refs.slice(), ref:null,
    hadCall:question.hadCall, wasMuted:question.wasMuted, intent:null, foreground:question.foreground===true, preparing:true};
  edgeRequest = transaction;
  if(state.status.unified_audio){
    try{
      transaction.ref=base64ToFile(question.image);
      hc.refs.splice(0,hc.refs.length,transaction.ref);
      showPage('home');stopPlayback();
      if(transaction.hadCall&&!hf.on)await wakeIris({keepMode:true});
      if(transaction.cancelled||edgeRequest!==transaction)return;
      if(transaction.wasMuted&&hf.on)pauseMic();
      openComposer({focus:false});
      const success=!!(await startDictation());
      if(transaction.cancelled||edgeRequest!==transaction){cancelDictation();return;}
      transaction.preparing=false;
      showEdgeFeedback(transaction,success?'正在听写 · 说完点完成，再确认发送':'截图已保留 · 可打字或重新转写',!success);
      await plugin.edgeReady({id:question.id,success,error:success?'':'转写麦克风未开启'});
    }catch{transaction.preparing=false;showEdgeFeedback(transaction,'截图已保留 · 可打字提问',true);}
    return;
  }
  await EdgeVoice.ask({image: question.image,
    active: () => !transaction.cancelled,
    rollback: () => { if(!transaction.foreground || transaction.cancelled) rollbackEdgeAttachment(transaction); },
    attach: async image => { transaction.ref=base64ToFile(image);hc.refs.splice(0,hc.refs.length,transaction.ref);renderRefs(); },
    wake: async () => {
      showPage("home");closeComposer();stopPlayback();transaction.intent=voiceIntent+1;
      showEdgeFeedback(transaction,"截图已挂好 · 正在开启麦克风…");
      const work=wakeIris();voiceVisual();return await work;
    },
    ready: async (success, error) => {
      transaction.preparing=false;
      if(!transaction.cancelled && edgeRequest===transaction)showEdgeFeedback(transaction,success ? "截图已挂好 · 直接说哪里不会" : error || "麦克风没能开启，截图已保留",!success);
      await plugin.edgeReady({id: question.id, success, error: error || ""});
    }});
}

function clearEdgeFeedback(){ $("#edge-feedback")?.remove(); }
function showEdgeFeedback(transaction,text,retry=false) {
  if(!transaction.foreground || (edgeRequest && edgeRequest!==transaction))return;
  let box=$("#edge-feedback");
  if(!box){box=h("div",{id:"edge-feedback",class:"edge-feedback",role:"status"});$("#hc-refs").before(box);}
  box.replaceChildren(h("span",{},text));
  if(retry)box.append(h("button",{type:"button",onclick:()=>retryEdgeQuestion(transaction)},"重新开麦"));
}
async function retryEdgeQuestion(transaction) {
  if(!hc.refs.includes(transaction.ref))return $("#edge-feedback")?.remove();
  if(transaction.preparing)return;
  if(state.status.unified_audio){
    openComposer({focus:false});
    const ok=await startDictation();
    showEdgeFeedback(transaction,ok?'正在转成文字 · 确认后发送':'请打字提问或检查麦克风权限',!ok);return;
  }
  transaction.cancelled=false;transaction.preparing=true;edgeRequest=transaction;
  transaction.intent=voiceIntent+1;stopPlayback();closeComposer();
  showEdgeFeedback(transaction,"截图已保留 · 正在开启麦克风…");
  const work=wakeIris();voiceVisual();const ok=await work;
  if(transaction.cancelled || edgeRequest!==transaction || transaction.intent!==voiceIntent)return;
  transaction.preparing=false;
  showEdgeFeedback(transaction,ok ? "截图已挂好 · 直接说哪里不会" : "麦克风没能开启，截图已保留",!ok);
}

let edgeRequest = null, cancelledEdgeId = 0;
function rollbackEdgeAttachment(transaction) {
  const refs = transaction.attachments;
  const index = refs.indexOf(transaction.ref);
  if(index>=0){refs.splice(index,1,...transaction.previous);renderRefs();}
}
function cancelEdgeQuestion(id, error = null) {
  cancelledEdgeId=Math.max(cancelledEdgeId,id);
  const transaction=edgeRequest;
  if(!transaction || transaction.id!==id)return;
  transaction.cancelled=true;transaction.preparing=false;
  const keepImage=!!error && transaction.foreground && hc.refs.includes(transaction.ref);
  if(!keepImage)rollbackEdgeAttachment(transaction);
  if(state.status.unified_audio){
    cancelDictation();
    if(!keepImage&&!hc.refs.length)closeComposer();
    if(keepImage)showEdgeFeedback(transaction,error,true);
    return;
  }
  if(transaction.intent!==voiceIntent)return; // A newer user action owns the call now.
  if(transaction.hadCall && hf.on && state.awake){voiceIntent++;hf.muted=transaction.wasMuted;voiceVisual();}
  else {if(keepImage)edgeRequest=null;sleepIris();}
  if(keepImage)showEdgeFeedback(transaction,error,true);
}

async function listenToEdge() {
  const plugin = irisPlugin();
  if (!nativeEdgeSupported) return;
  await plugin.addListener("edge", takeEdgeQuestion);
  await plugin.addListener("edgeCancel", ({id,error}) => cancelEdgeQuestion(id,error));
  await plugin.edgeListening();
  takeEdgeQuestion();
  askForOverlay();
}

// ---------- 首页：输入栏 ----------
// ＋ 截图（相册或别的应用分享进来，最多 3 张）、视频链接、文件；中间打字，🎙 说话转成文字（可以改了再发）；右边 ◉ 通话。
// 打字问的只显示回答；说话转文字问的回答读出来。通话中点中间一栏改成打字：先停下听，发完接着听。
// 通话中点 ＋ 选的截图挂在输入栏上方，跟你说的下一句话一起发。
// 视频精听先下线：贴链接就当普通消息发。恢复时换回 /https?:\/\/\S*(bilibili\.com|b23\.tv|youtube\.com|youtu\.be)/i
const VIDEO_LINK = /(?!)/;
const MAX_REFS = 3;
const hc = {
  mode: "message", take: null, dictated: false, pausedHf: false, callTyping: false, // callTyping：通话没断，只是在打字
  messageRefs: [], callRefs: [], mats: [], // mats：这句 @ 的资料 {id, title, kind}
  get refs() { return this.mode === "call" ? this.callRefs : this.messageRefs; }
};

function selectDockMode(mode) {
  if (mode === hc.mode) return;
  closePlusMenu();
  cancelDictation();
  hc.mode = mode;
  if (mode === "message") {
    if (hf.connecting) sleepIris();
    if (state.awake) openComposer({focus:false});
  } else {
    closeComposer();
  }
  renderRefs();
}

function updateBar() {
  const phase = hc.take?.phase || "idle";
  const bar = $("#home-bar");
  const live = state.awake || hf.connecting;
  if (bar.dataset.mode !== hc.mode) bar.dataset.mode = hc.mode;
  bar.toggleAttribute("data-live", hc.mode === "call" && live);
  if (hc.callTyping && !live) hc.callTyping = false;
  bar.toggleAttribute("data-calltype", hc.callTyping);
  bar.dataset.voice = dockGlow.voice;
  if (bar.dataset.phase !== phase) {
    bar.dataset.phase = phase;
    $("#plus-btn").setAttribute("aria-label", phase === "idle" ? "添加截图" : "取消听写");
    $("#hc-mic").setAttribute("aria-label", phase === "idle" ? "听写" : "完成听写");
  }
  const draft = $("#hc-input").value.trim() || hc.messageRefs.length || hc.mats.length;
  bar.toggleAttribute("data-draft", hc.mode === "message" && !!draft);
  $("#hc-send").disabled = !draft || state.sending || phase !== "idle";
}
function openComposer({ focus = true, placeholder = "问点什么…" } = {}) {
  if (hc.mode !== "message") {
    hc.callTyping = hc.mode === "call" && (state.awake || hf.connecting);
    hc.mode = "message"; cancelDictation();
  }
  closePlusMenu();
  if(state.awake && state.status.unified_audio&&!document.body.classList.contains('composing')){
    stopPlayback();++speech.turn;
    if(liveBusyTurn!==null){liveBusyTurn=null;setVoiceBusy(false);}
    for(const item of liveTurns.values())if(!item.done){
      item.done=true;item.cancelled=true;
      const line=item.homeTurn?.querySelector('.vs-line.ai');
      if(line)captionAi(item.reply||'',[],{pending:false,target:line});
    }
  }
  if (listeningOn()) { pauseMic(); hc.pausedHf = true; }
  hc.openedAt = Date.now();
  document.body.classList.add("composing");
  $("#hc-input").placeholder = placeholder;
  renderRefs();
  updateBar();
  if (focus) $("#hc-input").focus({preventScroll:true});
}
function closeComposer({ deferResume = false } = {}) {
  cancelDictation();
  document.body.classList.remove("composing");
  $("#hc-input").placeholder = "问点什么…";
  $("#hc-input").blur();
  // 通话中打字：收起（发出去、或点空白处什么也没写）就回到通话，接着听
  if (hc.callTyping) { hc.callTyping = false; if (state.awake || hf.connecting) hc.mode = "call"; }
  if (hc.mode === "call" && hc.pausedHf && !(state.status.unified_audio && (deferResume || hc.refs.length))) {
    hc.pausedHf = false; if (state.awake && hf.on && !hf.userMuted) unmuteMic();
  }
  updateBar();
}
$("#hc-input").addEventListener("focus", () => openComposer({ focus: false, placeholder: $("#hc-input").placeholder }));
// 点别处、什么也没写：收起（通话中就接着听）
const leaveIdleComposer = () => {
  // 刚弹出来就失焦（手机补发的按下、键盘弹起时 App 窗口一闪失焦）：不算“点了别处”，把焦点放回去
  if (document.body.classList.contains("composing") && Date.now() - (hc.openedAt || 0) < 700) {
    if (document.activeElement === document.body || !document.activeElement) $("#hc-input").focus({preventScroll:true});
    return;
  }
  if (!document.hasFocus()) return; // 整个页面失焦（切到别的 App、系统弹窗）：保持原样
  if (document.activeElement !== $("#hc-input") && !hc.take && !hc.refs.length && !hc.mats.length && !$("#hc-input").value.trim()
      && $("#plus-menu").classList.contains("pm-closed")) closeComposer();
};
$("#hc-input").addEventListener("blur", () => setTimeout(leaveIdleComposer, 200));
// 输入框里的 ＋ 和 🎙 不抢输入框的焦点：通话中点右边的“打字”时，手机补发的那次按下正好落在 🎙 上，
// 会把焦点抢走、输入框刚弹出就收起；打字时点这两个钮也不该让键盘收起
for (const id of ["#hc-mic", "#plus-btn"]) $(id).addEventListener("mousedown", (e) => e.preventDefault());

// 输入栏多高，对话流的底边就在它上面
new ResizeObserver(() => {
  const r = $(".home-controls").getBoundingClientRect();
  if (r.height) document.documentElement.style.setProperty("--bar-h", `${Math.round(r.height)}px`);
}).observe($(".home-controls"));

function addRefs(files) {
  // 通话中加截图：和点“打字”一样进入通话中打字，发完回到通话（不能直接切成打字模式，否则发完回不去）
  if (hc.mode === "call" && (state.awake || hf.connecting)) openComposer({focus:false});
  else selectDockMode("message");
  const room = MAX_REFS - hc.refs.length;
  if (files.length > room) toast(`最多 ${MAX_REFS} 张截图`, 2000);
  hc.refs.push(...files.slice(0, Math.max(0, room)));
  if(state.status.unified_audio){stopPlayback();openComposer({focus:false});}
  renderRefs();
}
function xIcon() { // 叉号用图形画：字符 × / ✕ 在不同字体里不居中
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = '<path d="M7 7l10 10M17 7L7 17"/>';
  return svg;
}
function renderRefs() {
  if(!hc.refs.length)clearEdgeFeedback();
  for (const image of $("#hc-refs").querySelectorAll("img")) URL.revokeObjectURL(image.src);
  $("#hc-refs").replaceChildren(...hc.refs.map((f, i) => h("div", { class: "hc-ref" },
    h("img", { src: URL.createObjectURL(f), alt: `截图 ${i + 1}` }),
    h("button", { type: "button", "aria-label": "去掉这张", onclick: () => {
      hc.refs.splice(i, 1); renderRefs();
      if(state.status.unified_audio&&!hc.refs.length&&!hc.mats.length&&!hc.take&&!$("#hc-input").value.trim())closeComposer();
    } }, xIcon()))), ...hc.mats.map((m, i) => h("div", { class: "hc-mat" },
      h("span", { class: "hc-mat-icon", "aria-hidden": "true" }, MAT_ICON[m.kind] || "📄"),
      h("span", { class: "hc-mat-title" }, m.title),
      h("button", { type: "button", "aria-label": `去掉资料 ${m.title}`, onclick: () => { hc.mats.splice(i, 1); renderRefs(); $("#hc-input").focus({preventScroll:true}); } }, xIcon()))));
  $("#hc-refs").classList.toggle("hidden", !hc.refs.length && !hc.mats.length);
  if(typeof resumeLiveAfterImage==='function')void resumeLiveAfterImage();
  updateBar();
}
// 跟着内容长高（最多 140px）；空了就回到一行高
const autoGrow = () => {
  const t = $("#hc-input");
  t.style.height = "auto";
  if (t.value) t.style.height = `${Math.min(t.scrollHeight, 140)}px`;
};
$("#hc-input").addEventListener("input", (e) => {
  // 刚打了一个 @（在开头或空格后面）：弹出资料列表，选了就变成输入框上方的标签，@ 字符去掉
  const t = e.target, pos = t.selectionStart;
  if (e.data === "@" && pos > 0 && t.value[pos - 1] === "@" && (pos === 1 || /\s/.test(t.value[pos - 2]))) {
    t.value = t.value.slice(0, pos - 1) + t.value.slice(pos);
    t.setSelectionRange(pos - 1, pos - 1);
    pickMaterial();
  }
  autoGrow(); if (!$("#hc-input").value) hc.dictated = false; updateBar();
});

// 选资料：只列处理好的，按上传日期分组；切成几份的列在一起。底部滑上来的卡，和更新说明同一种样式
async function pickMaterial() {
  let list;
  try { list = await api("/api/materials"); } catch (err) { return toast(err.message || "资料没读出来"); }
  const ready = list.filter((m) => m.status === "ready");
  const pending = list.filter((m) => ["processing", "transcribing", "preparing"].includes(m.status)).length;
  const close = () => { if (overlay.classList.contains("leaving")) return; overlay.classList.add("leaving"); setTimeout(() => overlay.remove(), 240); };
  const choose = (m) => {
    close();
    if (!hc.mats.some((x) => x.id === m.id)) hc.mats.push({ id: m.id, title: m.title, kind: m.kind });
    if (hc.mats.length > 5) { hc.mats.length = 5; toast("一次最多 @ 5 份资料"); }
    if (document.body.classList.contains("composing")) { renderRefs(); $("#hc-input").focus({preventScroll:true}); }
    else openComposer({ focus: true });
  };
  const rows = [];
  let day = null;
  for (const m of ready) {
    const d = m.created_at.slice(0, 10);
    if (d !== day) { day = d; rows.push(h("h3", { class: "us-date mp-day" }, dayHeading(d))); }
    rows.push(h("button", { type: "button", class: "mp-item", onclick: () => choose(m) },
      h("span", { class: "mat-icon", "aria-hidden": "true" }, MAT_ICON[m.kind] || "📄"),
      h("span", { class: "mp-main" }, h("span", { class: "mp-title" }, m.title),
        h("span", { class: "mp-meta" }, [MAT_KIND[m.kind], m.part_total ? m.part_label : materialSize(m)].filter(Boolean).join(" · ")))));
  }
  const empty = h("p", { class: "muted mp-empty" }, pending ? `有 ${pending} 份资料还在处理，好了就能 @。` : "还没有处理好的资料。去菜单里的「资料」上传一份。");
  const overlay = h("div", { class: "dialog-overlay update-sheet", onclick: (e) => e.target === overlay && close() },
    h("div", { class: "us-card", role: "dialog", "aria-modal": "true", "aria-label": "@ 资料" },
      h("div", { class: "us-grip", "aria-hidden": "true" }),
      h("div", { class: "us-head" }, h("h2", {}, "@ 资料"), ready.length ? h("span", { class: "us-date" }, `${ready.length} 份可用`) : null),
      h("div", { class: "us-body" }, ...(rows.length ? rows : [empty]), rows.length && pending ? h("p", { class: "muted mp-empty" }, `还有 ${pending} 份在处理`) : null),
      h("button", { type: "button", class: "us-ok", onclick: () => { close(); if (!rows.length) showPage("materials"); } }, rows.length ? "取消" : "去上传")));
  document.body.append(overlay);
}
$("#hc-input").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(pointer: fine)").matches) { e.preventDefault(); homeSend(); }
});
$("#home-bar").addEventListener("submit", (e) => { e.preventDefault(); haptic("tick"); homeSend(); });

// 通话中带截图：先把这句和截图存成消息，再让通话会话把图发进这通电话
async function sendCallImages(text, refs, mats = []) {
  const convId = state.convId;
  try {
    const form = new FormData();
    form.append("text", text);
    refs.forEach((f) => form.append("images", f, f.name || "screenshot.jpg"));
    if (mats.length) { form.append("materials", mats.map((m) => m.id).join(",")); hf.materialsNote = true; }
    const res = await api(`/api/conversations/${convId}/call-input`, { method: "POST", body: form });
    if (!liveVoice.typed(text, res.message.id)) toast("通话断了，截图已存下", 3500);
  } catch (err) {
    toast(err.message || "截图没发出去", 3500);
  }
}

async function homeSend() {
  if (hc.mode !== "message" || hc.take) return;
  const text = $("#hc-input").value.trim();
  if (!text && !hc.refs.length && !hc.mats.length) return;
  if (state.sending) return toast("Iris 还在回答");
  // 只在通话中（含通话中暂停去打字）自动念回复；不在通话时只显示，点了才念
  const refs = hc.refs.splice(0), mats = hc.mats.splice(0), spoken = !!(state.awake && hf.on);
  hc.dictated = false;
  $("#hc-input").value = "";
  // 通话中打字或带截图：直接发进这通电话，由通话里的 Iris 用声音回答；通话不断、上下文都在这通电话里
  const inCall = state.awake && hf.on && liveVoice?.ready && liveConv === state.convId && text.length <= 4000;
  if (inCall && !refs.length && !mats.length && liveVoice.typed(text)) {
    renderRefs(); autoGrow(); closeComposer();
    return;
  }
  if (inCall && (refs.length || mats.length)) {
    renderRefs(); autoGrow(); closeComposer();
    return sendCallImages(text, refs, mats);
  }
  const videoLink=!refs.length&&!mats.length&&VIDEO_LINK.test(text);
  // Mark the request busy before clearing attachment UI or unmuting the composer;
  // either can otherwise resume the live call with pre-upload history.
  const sending=videoLink?null:sendText(text,refs,null,{spoken,materials:mats});
  renderRefs();
  autoGrow();
  closeComposer({deferResume:state.status.unified_audio});
  if (videoLink) return Listen.fromText(text); // 贴的是视频链接：精听
  return sending;
}

// 🎙 说话转成文字：免按键语音开着时借用它的麦克风，没开就单独录
function showDictationLevel(data, rate) {
  dockGlow.mic = rmsOf(data);
  feedLiveDictation(hc.take, data, rate);
}

// 边说边出字：声音同时送去实时识别（/api/dictate/live），输入框里先出字；连不上就退回说完整段转写
function openLiveDictation(take) {
  const url = new URL("/api/dictate/live", location.href);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  if (state.status.account_id) url.searchParams.set("account", state.status.account_id);
  const live = take.live = {ws:null, ready:false, failed:false, queue:[], text:"", stash:"", shown:"", final:null, waiters:[]};
  const settle = (text) => { if (live.final === null) live.final = text; live.waiters.splice(0).forEach(fn => fn(text)); };
  try { live.ws = new WebSocket(url.href); } catch { live.failed = true; return; }
  live.ws.binaryType = "arraybuffer";
  live.ws.onmessage = (e) => {
    let m; try { m = JSON.parse(e.data); } catch { return; }
    if (m.type === "ready") { live.ready = true; live.queue.splice(0).forEach(b => live.ws.send(b)); }
    else if (m.type === "partial") { live.text = m.text || ""; live.stash = m.stash || ""; if (hc.take === take) renderLiveText(take); }
    else if (m.type === "final") settle((m.text || "").trim());
    else if (m.type === "error") { live.failed = true; settle(""); }
  };
  live.ws.onclose = live.ws.onerror = () => { if (live.final === null) { live.failed = true; settle(""); } };
}
function feedLiveDictation(take, data, rate) {
  const live = take?.live;
  if (!live || live.failed || take.phase !== "recording" || !rate) return;
  const out = downsample(data, rate, 16000), pcm16 = new Int16Array(out.length);
  for (let i = 0; i < out.length; i++) { const v = Math.max(-1, Math.min(1, out[i])); pcm16[i] = v < 0 ? v * 0x8000 : v * 0x7fff; }
  if (live.ready && live.ws.readyState === 1) live.ws.send(pcm16.buffer);
  else if (live.queue.length < 100) live.queue.push(pcm16.buffer);
}
// finish=true：说完了，等最终结果（最多 5 秒）；拿不到返回空字符串，由整段转写兜底
function closeLiveDictation(take, finish) {
  const live = take?.live;
  if (!live) return Promise.resolve("");
  if (!finish || live.failed || !live.ws) { try { live.ws?.close(); } catch {} return Promise.resolve(""); }
  if (live.final !== null) return Promise.resolve(live.final);
  return new Promise((resolve) => {
    live.waiters.push(resolve);
    try { if (live.ws.readyState === 1 && live.ready) live.ws.send("end"); else { live.failed = true; resolve(""); } } catch { resolve(""); }
    setTimeout(() => { if (live.final === null) { live.failed = true; resolve(""); try { live.ws.close(); } catch {} } }, 5000);
  });
}
// 已确定的字是正常颜色，还在变的是灰的；新出来的那一段从模糊里浮出来
function renderLiveText(take) {
  const live = take.live;
  const before = $("#hc-input").value.trimEnd();
  const solid = (before ? before + " " : "") + live.text, full = solid + live.stash;
  let same = 0;
  const prev = live.shown;
  while (same < prev.length && same < full.length && prev[same] === full[same]) same++;
  live.shown = full;
  const part = (from, to, cls) => {
    if (to <= from) return null;
    const span = document.createElement("span");
    if (cls) span.className = cls;
    span.textContent = full.slice(from, to);
    return span;
  };
  const cut = Math.min(same, solid.length), soft = Math.max(same, solid.length);
  const p = document.createElement("p");
  p.style.margin = "0";
  p.append(...[part(0, cut, ""), part(cut, solid.length, "new"), part(solid.length, soft, "soft"), part(soft, full.length, "soft new")].filter(Boolean));
  $("#hc-live").replaceChildren(p);
}

function cancelDictation() {
  const take = hc.take;
  if (!take) return;
  hc.take = null;
  take.request.abort();
  void closeLiveDictation(take, false);
  if (take.capture.ctx) stopRecording(false, take.capture);
  $("#hc-live").replaceChildren();
  dockGlow.mic = 0;
  updateBar();
}

async function startDictation() {
  if (hc.take) return false;
  openComposer({focus:false});
  unlockAudio();
  const take = {phase:"starting", capture:{}, chunks:[], borrowed:hf.on, request:new AbortController()};
  hc.take = take;
  updateBar();
  try {
    if (!take.borrowed) {
      const ok = await startRecording(data => {
        if (hc.take !== take) return;
        take.capture.chunks.push(data);
        showDictationLevel(data, take.capture.ctx?.sampleRate);
      }, take.capture);
      if (!ok || hc.take !== take) {
        if (take.capture.ctx) stopRecording(false, take.capture);
        return false;
      }
    }
    take.phase = "recording";
    const before = $("#hc-input").value.trim();
    $("#hc-live").textContent = before ? before + " " : "";
    openLiveDictation(take);
    wakeGlow();
    return true;
  } catch (err) {
    take.capture.stream?.getTracks().forEach(track => track.stop());
    if (hc.take === take) toast(err.message || "麦克风没能开启", 4000);
    return false;
  } finally {
    if (hc.take === take && take.phase !== "recording") cancelDictation();
    updateBar();
  }
}

async function finishDictation() {
  const take = hc.take;
  if (take?.phase !== "recording") return;
  take.phase = "transcribing";
  updateBar();
  try {
    let wav, speech;
    if (take.borrowed) {
      const samples = new Float32Array(take.chunks.reduce((n, c) => n + c.length, 0));
      let offset = 0;
      for (const chunk of take.chunks) { samples.set(chunk, offset); offset += chunk.length; }
      const out = downsample(samples, hf.rate, 16000);
      speech = speechLevel(out, 16000).speech;
      wav = encodeWav(out, 16000);
    } else {
      wav = stopRecording(true, take.capture);
      speech = take.capture.level?.speech || 0;
    }
    if (!wav || speech < 0.2) return toast("没听清，再说一次", 2000);
    let text = await closeLiveDictation(take, true);
    if (hc.take !== take) return;
    if (!text) { // 实时识别没成：整段再转一次
      const form = new FormData();
      form.append("audio", wav, "dictation.wav");
      ({text} = await api("/api/transcribe", { method:"POST", body:form, signal:take.request.signal }));
    }
    if (hc.take !== take || !text?.trim()) return;
    const box = $("#hc-input");
    box.value = [box.value.trimEnd(), text.trim()].filter(Boolean).join(" ");
    hc.dictated = true;
    hc.take = null;
    $("#hc-live").replaceChildren();
    dockGlow.mic = 0;
    updateBar();
    autoGrow();
    box.focus({preventScroll:true});
  } catch (err) {
    if (hc.take === take) toast(err.message, 4000);
  } finally {
    if (hc.take === take) cancelDictation();
  }
}
// 🎙：开始听写；听写中它是 ✓（完成）。＋ 在听写中是 ×（取消）
$("#hc-mic").addEventListener("click", () => { haptic("tick"); hc.take ? finishDictation() : startDictation(); });

// ＋：相册截图 / 视频链接 / 文件
const PLUS_ITEMS = [...$("#plus-menu").children];
// ＋ 跟着菜单转：打开转成 ×，收起转回来
new MutationObserver(() => $("#plus-btn").setAttribute("aria-expanded", String(!$("#plus-menu").classList.contains("pm-closed"))))
  .observe($("#plus-menu"), { attributes: true, attributeFilter: ["class"] });
let plusRequest = 0;
function closePlusMenu() {
  plusRequest++;
  $("#plus-menu").classList.add("pm-closed");
  if ($("#plus-menu").firstElementChild !== PLUS_ITEMS[0]) $("#plus-menu").replaceChildren(...PLUS_ITEMS);
}
$("#plus-btn").addEventListener("click", (e) => {
  plusRequest++;
  e.stopPropagation();
  if (hc.take) { haptic("tick"); cancelDictation(); return; }
  unlockAudio();
  if ($("#plus-menu").classList.contains("pm-closed")) $("#plus-menu").replaceChildren(...PLUS_ITEMS);
  $("#plus-menu").classList.toggle("pm-closed");
});
// 点空白处收起 ＋ 菜单。用按下（捕获阶段）判断：首页背景、字幕等地方的触摸手势不一定会产生 click，
// 只靠 click 时点空白经常收不起来。这一下只用来收菜单，紧跟着的那次 click 吞掉，免得顺手触发底下的东西。
let plusSwallowClick = 0;
document.addEventListener("pointerdown", (e) => {
  const path = e.composedPath();
  if ($("#plus-menu").classList.contains("pm-closed") || path.includes($("#plus-menu")) || path.includes($("#plus-btn"))) return;
  closePlusMenu();
  plusSwallowClick = Date.now();
  if (hc.callTyping) setTimeout(leaveIdleComposer, 0); // 通话中打开 ＋ 又点了空白处：回到通话
}, true);
document.addEventListener("click", (e) => {
  if (plusSwallowClick && Date.now() - plusSwallowClick < 600) { e.stopPropagation(); e.preventDefault(); }
  plusSwallowClick = 0;
}, true);
$("#plus-menu").addEventListener("click", (e) => {
  const act = e.target.closest("button[data-plus]")?.dataset.plus;
  if (!act) return;
  closePlusMenu();
  if (act === "images") $("#hc-images").click(); // 系统的照片选择器
  else if (act === "material") pickMaterial();
  else if (act === "link") openComposer({ placeholder: "粘贴 B 站或 YouTube 视频链接" });
  else if (act === "file") showFileDialog();
  else if (act === "videos") showVideoMenu();
});

// ＋ → 听过的视频：最近 7 天精听过的，今天的在前；点一个就打开，从上次停的地方接着听
async function showVideoMenu() {
  const request = ++plusRequest, epoch = navigationEpoch;
  const menu = $("#plus-menu");
  menu.replaceChildren(h("div", { class:"pm-title" }, "听过的视频 · 正在读取…"));
  menu.classList.remove("pm-closed"); // 读取中也是可返回、可点空白处取消的这一层。
  const list = await api("/api/listen/recent").catch(err => {
    if (request === plusRequest && epoch === navigationEpoch) { closePlusMenu();toast(err.message,3000); }
  });
  if (!list || request !== plusRequest || epoch !== navigationEpoch || currentPage !== "home") return;
  if (!list.length) { closePlusMenu();return toast("最近 7 天还没有精听过视频：点 ＋ → 视频链接 贴一个",3000); }
  const mins = (s) => (s ? `${Math.round(s / 60)} 分钟` : "");
  menu.replaceChildren(h("div", { class: "pm-title" }, "听过的视频"),
    ...list.map((v) => h("button", { type: "button", role: "menuitem", onclick: () => { closePlusMenu(); Listen.reopen(v.id); } },
      v.title, h("small", {}, [v.today ? "今天" : v.date, mins(v.duration), v.summary].filter(Boolean).join(" · ")))));
  menu.classList.remove("pm-closed");
}
$("#hc-images").addEventListener("change", async (e) => {
  const files = [...e.target.files];
  e.target.value = "";
  if (!files.length) return;
  addRefs(await Promise.all(files.map(shrinkImage)));
  if (!state.status.unified_audio && state.awake && !document.body.classList.contains("composing")) toast("截图挂好了：直接开口问", 2500);
  else openComposer();
});

// ---------- 安卓 App：别的应用"分享到 Saturn English" ----------
// 刷视频时截图 → 分享给 Iris：回到首页，截图成为输入框里的引用（最多 3 张），打字或说话转文字问哪里不会。
// 分享视频链接：做成精听资料；分享一段文字：放进输入框。

function listenToShare() {
  const plugin = irisPlugin();
  if (!plugin?.takeShare) return;
  plugin.addListener("share", takeShare);
  takeShare(); // 是被分享打开的：网页加载完时可能已经在等着了
}

async function takeShare() {
  let s;
  try {
    s = await irisPlugin().takeShare();
  } catch {
    return;
  }
  const images = s?.images || [];
  const text = [s?.subject, s?.text].filter(Boolean).join(" ").trim();
  if (!images.length && !text) return;
  showPage("home");
  if (!images.length && VIDEO_LINK.test(text)) return Listen.fromText(text); // 视频链接：精听
  if (images.length) addRefs(images.map(base64ToFile));
  if (text) $("#hc-input").value = text.replace(/\s+/g, " ").slice(0, 2000);
  if (!state.status.unified_audio && state.awake && images.length && !text) return toast("截图挂好了：直接开口问", 2500);
  openComposer();
  if (images.length) toast("截图已添加", 1800);
}

function base64ToFile(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new File([bytes], "screenshot.jpg", { type: "image/jpeg" });
}

// 首次打开时说明边缘条；系统悬浮层权限仍由用户授予。
async function askForOverlay() {
  const plugin = irisPlugin();
  if (!plugin) return;
  try {
    if ((await plugin.overlay()).granted || localStorage.getItem("overlayAsked")) return;
    localStorage.setItem("overlayAsked", "1");
  } catch {
    return;
  }
  const go = await chooseDialog("开启屏幕边缘条？\n\n回到桌面或其他软件，向内滑动边缘条点“截图问”，截取画面后会自动打开 App 并开启收音。待命时不收音，截图成功后才自动开麦。\n\n请在系统页面允许“显示在其他应用上层”。",
    [{ label: "去开启", value: true, class: "primary" }, { label: "以后再说", value: null }]);
  if (go) plugin.requestOverlay().catch(() => {});
}

// 轻震动：开始 / 结束通话、发出一句、点选东西。网页里什么都不做
function haptic(kind = "tick") {
  irisPlugin()?.haptic?.({ kind }).catch(() => {});
}

// 在安卓 App 里：麦克风开着时启动前台服务（通知栏常驻“Iris 正在对话”），切到别的应用、关屏也不断；网页里什么都不做
function keepAliveInApp(on) {
  const plugin = window.Capacitor?.isNativePlatform?.() && window.Capacitor.Plugins?.Iris;
  if (!plugin) return;
  (on ? plugin.start() : plugin.stop()).catch((err) => on && toast(err?.message || "后台对话没能开启", 4000));
  // 声音出口：开麦克风后系统会切到通话模式（不少手机就改走听筒），等它切完再指定：扩声器，戴耳机走耳机
  if (plugin.audioRoute) setTimeout(() => plugin.audioRoute({ call: on && hf.on }).catch(() => {}), on ? 600 : 0);
}

const rmsOf = (data) => Math.sqrt(data.reduce((s, x) => s + x * x, 0) / data.length);

function hfCapture(voicedMs) {
  hf.chunks = [...hf.preroll];
  hf.voicedMs = voicedMs; // 触发插话的声音也属于这一句，不从“确认打断”时重新计时。
  hf.quietMs = hf.loud = 0;
  hf.captureMs = hf.chunks.reduce((n, c) => n + c.length, 0) / hf.rate * 1000;
  hfSetState("capturing");
}

function hfFrame(data) {
  hf.lastFrameAt=Date.now();
  dockGlow.mic = hf.muted || hf.focusPaused ? 0 : rmsOf(data);
  if (hc.take?.borrowed && hc.take.phase === "recording") {
    showDictationLevel(data, hf.rate);
    hc.take.chunks.push(data);
    return;
  }
  if (!hf.on || hf.muted || hf.focusPaused) return;
  if(state.status.unified_audio && hc.refs.length){openComposer({focus:false});return;}
  if(typeof liveVoice!=='undefined'&&liveVoice?.active) {
    if(!liveVoice.ready)return; // 断线期间不偷偷切到兼容识别，也不重传不确定是否已提交的声音。
    if(hc.refs.length){liveVoice.close();liveImagePending=true;hfListen();}
    else {
      const level=rmsOf(data),ms=data.length/hf.rate*1000;
      if(hf.semantic){
        // All microphone audio reaches semantic detection; amplitude is not intent.
        // Echo/noise suppression belongs to the capture pipeline, not destructive interruption.
        livePlaybackState(liveAudible());
        liveFrame(data);
        if(hf.state==='capturing')Iris.level(Math.min(1,level*14));
        return;
      }
      if(speech.playing||pcm.sources.size||Listen.playing()){
        hf.preroll.push(data);
        let n=hf.preroll.reduce((sum,x)=>sum+x.length,0);
        while(hf.preroll.length>1&&n>hf.rate*.5)n-=hf.preroll.shift().length;
        hf.loud=level>Math.max(.018,Math.min(.035,hf.floor*2.5))?hf.loud+ms:0;
        if(hf.loud<180){liveFrame(new Float32Array(data.length));return;}
        if(Listen.playing())Listen.pause();stopPlayback();
        for(const frame of hf.preroll)liveFrame(frame);
        hf.preroll=[];hf.loud=0;return;
      }
      liveFrame(data);
      if(hf.state!=='capturing' && level<.025)hf.floor=Math.max(.002,Math.min(.015,hf.floor*.95+level*.05));
      if(hf.state==='capturing')Iris.level(Math.min(1,level*14));
      return;
    }
  }
  const rms = rmsOf(data);
  // 按音频长度计时，避免锁屏时桥接回调成批到达，把一整句话误判成短噪音。
  const ms = data.length / hf.rate * 1000;
  const threshold = Math.max(0.012, hf.floor * 3);
  if (hf.state === "listening" || hf.state === "speaking" || hf.state === "waiting") {
    hf.preroll.push(data); // 保留开口前一小段，免得第一个音被切掉
    let samples = hf.preroll.reduce((n, c) => n + c.length, 0);
    while (hf.preroll.length > 1 && samples > hf.rate * 0.5) samples -= hf.preroll.shift().length;
  }
  if ((hf.state === "listening" || hf.state === "waiting") && !Listen.playing()) {
    if (rms > threshold) {
      if (hf.state === "waiting") {
        hf.loud += ms;
        if (hf.loud >= 400) {
          stopPlayback();
          hfCapture(hf.loud); // preroll 保留确认前的开口；短噪音不废掉正在生成的回复。
        }
      } else hfCapture(ms);
    } else {
      hf.loud = 0;
      hf.floor = hf.floor * 0.95 + rms * 0.05; // 跟踪环境噪音
    }
  } else if (hf.state === "capturing") {
    hf.chunks.push(data);
    Iris.level(Math.min(1, rms * 14));
    hf.captureMs += ms;
    if (rms > threshold) { hf.voicedMs += ms; hf.quietMs = 0; }
    else hf.quietMs += ms;
    if (hf.quietMs > SILENCE_MS || hf.captureMs > 60000) hfFinish();
  } else if (hf.state === "speaking" || ((hf.state === "listening" || hf.state === "waiting") && Listen.playing())) {
    // 插话要求更响、持续约 0.25 秒，减少把 AI 自己的声音（或精听素材里的声音）当成插话
    hf.loud = rms > Math.max(0.04, hf.floor * 6) ? hf.loud + ms : 0;
    if (hf.loud >= 240) {
      if (Listen.playing()) Listen.pause(); // 精听时开口：素材停在这里，问的就是这一句
      stopPlayback();
      hfCapture(hf.loud);
    }
  }
}

function hfFinish() {
  if (hf.voicedMs < 400) { typeof toast==='function' && toast('没听清，再说一次',2200);return hfListen(); }
  const length = hf.chunks.reduce((n, c) => n + c.length, 0);
  const samples = new Float32Array(length);
  let offset = 0;
  for (const c of hf.chunks) { samples.set(c, offset); offset += c.length; }
  hf.chunks = [];
  hfSetState("waiting");
  sendVoice(encodeWav(downsample(samples, hf.rate, 16000), 16000));
}

// ---------- 语音对话：AI 回复的听力按钮 ----------

const revealed = new Set(); // 本次打开后点过“显示文字”的消息

function renderSpokenReply(m, el) {
  if (!m.text?.trim() && m.markers?.some((mk) => mk.kind === "play")) {
    el.append(h("div", { class: "md" }, ...renderReply(replyDisplayText(m.text, m.markers))));
    return; // 原声按钮由 buildMessage 添加，不生成朗读空文字的重播/慢速按钮。
  }
  const textBox = h("div", { class: "md" }, ...renderReply(m.text));
  const hidden = textHidden() && !revealed.has(m.id);
  if (hidden) textBox.classList.add("hidden");
  const reveal = h("button", {
    onclick: () => { revealed.add(m.id); textBox.classList.remove("hidden"); reveal.remove(); },
  }, "显示文字");
  el.append(...[
    hidden && h("div", { class: "muted" }, "🔊 语音回复"),
    textBox,
    h("div", { class: "voice-actions" },
      h("button", { onclick: () => replayMessage(m, 1) }, "重播"),
      h("button", { onclick: () => replayMessage(m, 0.75) }, "慢速"),
      hidden && reveal),
  ].filter(Boolean));
}

// ---------- GAP 渲染（列表与复习共用） ----------

const STATUS_NAMES = { active: "学习中", observing: "观察中", solved: "较稳定" };

// 对话里顺带复习的结果：下次什么时候复习
function describeNext(g) {
  if (g.status === "solved") return "较稳定 🎉";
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
    e.conversation_id && h("button", { class: "ghost small-link", onclick: () => openDay(e.conversation_id) }, "查看原对话 ›"));
}

function renderGapHead(g) {
  return [
    h("span", { class: "anchor" }, g.unit.display),
    g.unit.sense && h("span", { class: "muted" }, `（${g.unit.sense}）`),
    h("span", { class: "tag" }, `${g.category} · ${g.label}`),
    g.status !== "active" && h("span", { class: "tag" }, STATUS_NAMES[g.status]),
    g.encounters.length > 1 && h("span", { class: "tag" }, `遇到 ${g.encounters.length} 次`),
    g.unit.possible_dup_of && h("span", { class: "tag warn" }, "可能重复"),
  ];
}

// ---------- GAP 列表：按单元分组 ----------

const GAP_TYPES = ["看不懂", "不会用", "说错写错", "听不出", "分不清"];
const SKILLS = ["读", "听", "说", "写"];
const UNIT_TYPE_NAMES = { word: "单词", chunk: "词块", expression: "表达", grammar: "语法", pronunciation: "发音" };
const CATEGORIES = ["单词", "表达", "语法", "语音", "语篇", "语用"]; // GAP 分类树的六个大类（app/gap_tree.json）
const LEGACY_CATEGORY = { 发音: "语音", 听力: "语音" }; // 分类树之前的类别
const CARD_CATEGORIES = [...CATEGORIES, "其他"];
const LABELS = ["不懂", "说不出", "说错", "不地道", "分不清"];
const gapState = { all: [], category: "", sheet: null, pending: null };
// 和土星环上一样的颜色：一眼对上是哪一类
const CAT_COLORS = { 单词: "#f6c77a", 表达: "#f0955a", 语法: "#e0607a", 语音: "#b65cc0", 语篇: "#6f86e6", 语用: "#3fbfb2" }; // 和土星环一致（取自土星壁纸的环）

const unitLabel = (u) => (u.sense ? `${u.display}（${u.sense}）` : u.display);
const gapCategory = (g) => { const c = g.card?.category || g.category; return LEGACY_CATEGORY[c] || c; };
// 方向：v3 卡片直接带；旧卡按“卡在哪”的标签换算
const LABEL_DIRECTION = { 不懂: "英→中", 分不清: "英→中", 说不出: "中→英", 说错: "中→英", 不地道: "不地道" };
const gapDirection = (g) => g.card?.direction || LABEL_DIRECTION[g.label] || "";
const gapLeaf = (g) => g.card?.leaf || (g.card?.subtype && g.card.subtype !== "其他" ? g.card.subtype : "");
// 学到这张卡的那一天（凌晨 4 点分界）
const gapDay = (g) => g.card?.episode?.day || new Date(new Date(g.created_at).getTime() - 4 * 3600e3).toISOString().slice(0, 10);
const plainLine = (text) => (text || "").replace(/[*_`#>]/g, "").replace(/\s+/g, " ").trim();

// 被忽略单元下的观察只在「已忽略」里出现
function gapInFilter(g, status) {
  if (status === "ignored") return g.unit.ignored;
  if (g.unit.ignored && g.status === "observing") return false;
  return !status || g.status === status;
}

function matchesSearch(g, q) {
  if (!q) return true;
  const text = [g.unit.display, g.unit.sense, g.unit.key, g.recall_question, g.answer,
    g.card?.title, g.card?.content, g.card?.subtype,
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

// 列表第一次加载：先放几条灰色占位，数据到了再换，不从空白里突然冒出来。很快就到的不放，免得一闪
function withSkeleton(box, rows, loading) {
  if (box.children.length) return loading;
  const t = setTimeout(() => box.replaceChildren(...Array.from({ length: rows }, (_, i) =>
    h("div", { class: "skel", style: `animation-delay:${i * 60}ms` }))), 120);
  return loading.finally(() => {
    clearTimeout(t);
    if (box.querySelector(".skel")) box.replaceChildren();
  });
}
function listLoadFailed(box, err, retry) {
  const message = err instanceof TypeError ? "网络连接失败，请检查网络后重试" : err.message;
  if (box.children.length && !box.querySelector(".list-retry")) return toast(message, 4000);
  const row = h(box.tagName === "UL" ? "li" : "div", { class: "empty list-retry" },
    h("p", { role: "status" }, message), h("button", { type: "button", class: "ghost", onclick: retry }, "重试"));
  box.replaceChildren(row);
}
async function loadGaps() {
  const epoch = navigationEpoch;
  const wanted = gapState.pending;
  gapState.pending = null;
  let gaps;
  try { gaps = await withSkeleton($("#gap-list"), 8, api("/api/gaps")); }
  catch (err) {
    if (epoch === navigationEpoch) listLoadFailed($("#gap-list"), err, loadGaps);
    return;
  }
  if (epoch !== navigationEpoch) return;
  gapState.all = gaps;
  graphData = null;
  graphUnmount();
  if (document.body.classList.contains("graph-open")) graphMount();
  renderGaps();
  const hit = wanted == null ? null : gaps.find((g) => g.id === wanted);
  if (hit) openUnitSheet(hit.unit.id, hit.id);
}

// GAP 库：一个总览。顶部是搜索框和两个选择器：日期（日历）、类型（小菜单），右侧滚轮拨到相邻的日期或类型。
// 什么都不选：六个大类折叠着，只露出类名和张数；选了日期：那天的卡按对话段排，伴随卡挂在主卡下面；
// 选了类型：只看这一类。一行只有一句问题，答案、方向、小类都在点开的卡片里。
// 忽略了的单元平时不显示，在类型里选“已忽略”才看得到，点开可以取消忽略
const IGNORED = "已忽略";
const ROLE_ORDER = { main: 0, side: 1, error: 2 };
const WEEKDAYS = "日一二三四五六";
gapState.open = new Set();
gapState.day = "";

function gapCounts() {
  const all = gapState.all.filter((g) => !g.unit.ignored);
  const count = (c) => all.filter((g) => !c || gapCategory(g) === c).length;
  const cats = [...CATEGORIES, ...(all.some((g) => !CATEGORIES.includes(gapCategory(g))) ? ["其他"] : [])];
  const ignored = new Set(gapState.all.filter((g) => g.unit.ignored).map((g) => g.unit.id)).size;
  return { count, cats, ignored };
}
// 类型选项的顺序（滚轮按这个走）
function typeOptions() {
  const { cats, ignored } = gapCounts();
  return ["", ...cats, ...(ignored ? [IGNORED] : [])];
}
// 有卡的日子，最新的在前（滚轮按这个走）；跟着当前类型
function cardDays() {
  const days = new Map();
  for (const g of gapState.all) {
    if (gapState.category === IGNORED ? !g.unit.ignored : g.unit.ignored) continue;
    if (gapState.category && gapState.category !== IGNORED && gapCategory(g) !== gapState.category) continue;
    days.set(gapDay(g), (days.get(gapDay(g)) || 0) + 1);
  }
  return new Map([...days].sort((a, b) => b[0].localeCompare(a[0])));
}

// ===== GAP 图谱：一级页面，画布处理平移和缩放 =====
// 一开始往左拖就挂上、拉数据，滑到位时已经画好。离开 GAP 库或数据刷新才卸掉
let gapMap = null, gapMapRequest = 0, graphData = null, gapBranchFilter = null;
function graphMount() {
  if (gapMap || graphMount.pending) return;
  const request = ++gapMapRequest, status = $("#graph-status");
  graphMount.pending = true;
  status.hidden = false; status.textContent = "正在打开图谱…";
  graphData ??= api("/api/gap-graph");
  Promise.all([import("/static/gap-map.js?v=drawer2"), graphData]).then(([module, graph]) => {
    graphMount.pending = false;
    if (request !== gapMapRequest || gapMap) return;
    gapMap = module.createGapMap($("#graph-stage"), graph, {
      openCard: n => openUnitSheet(n.unit_id, n.gap_id),
      // 点了分支「在列表中查看」：回到列表，只看这一枝
      showList: (n, ids) => {
        showPage("gaps");
        gapState.category = n.category; gapState.day = "";
        gapBranchFilter = n.kind === "category" ? null : { id: n.id, category: n.category, ids: new Set(ids) };
        renderGaps();
      },
      // 切到土星：装好、显出来；切回图谱：土星停下
      saturn: {
        host: $("#graph-saturn"),
        show: () => { $("#graph-layer").dataset.mode = "saturn"; saturnShow(); },
        hide: () => { $("#graph-layer").dataset.mode = "graph"; saturnHide(); },
        filter: (f) => { saturnFilter = { type: "saturn:filter", category: f.category || null, day: f.day || null }; saturnTell(saturnFilter); },
      },
      haptic: () => haptic("tick"),
      drawerPointer: graphDrawerPointer,
      menu: () => toggleDrawer(),
      loaded: () => { status.hidden = true; },
    });
  }).catch(() => {
    graphMount.pending = false;
    if (request !== gapMapRequest) return;
    graphData = null;
    status.hidden = false;
    status.replaceChildren(h("button", { type: "button", onclick: () => { graphUnmount(); graphMount(); } }, "图谱加载失败，重试"));
  });
}
function graphUnmount() {
  gapMapRequest++; graphMount.pending = false;
  gapMap?.destroy(); gapMap = null;
}
async function openGraph() {
  graphMount();
  document.body.classList.add("graph-open");
  $("#graph-layer").setAttribute("aria-hidden", "false");
  // 点卡片要用 GAP 库的数据（直接从菜单进图谱、还没开过 GAP 库时补拉一次）
  if (!gapState.all.length) { const epoch = navigationEpoch; const gaps = await api("/api/gaps").catch(() => null); if (gaps && epoch === navigationEpoch) gapState.all = gaps; }
}
function closeGraph() {
  document.body.classList.remove("graph-open");
  $("#graph-layer").setAttribute("aria-hidden", "true");
}
function renderGaps() {
  const q = $("#gap-search").value.trim().toLowerCase();
  if (gapState.category === IGNORED && !gapCounts().ignored) gapState.category = "";
  if (gapBranchFilter?.category !== gapState.category) gapBranchFilter = null;
  const found = gapState.all.filter(g => matchesSearch(g,q) && (!gapBranchFilter || gapBranchFilter.ids.has(g.id)));
  const list = (gapState.category === IGNORED ? found.filter((g) => g.unit.ignored)
    : found.filter((g) => !g.unit.ignored && (!gapState.category || gapCategory(g) === gapState.category)))
    .filter((g) => !gapState.day || gapDay(g) === gapState.day);
  const day = gapState.day;
  $("#gap-date-label").textContent = day ? `${Number(day.slice(5, 7))}/${Number(day.slice(8, 10))}` : "日期";
  $("#gap-date-ctl").classList.toggle("on", !!day);
  $("#gap-type-label").textContent = gapState.category || "类型";
  $("#gap-type-ctl").classList.toggle("on", !!gapState.category);
  syncGapDateWheel();
  syncGapTypeWheel();
  const box = $("#gap-list");
  const searching = !!q;
  let groups;
  if (day) groups = groupByDay(list).map((group) => ({ ...group, forceOpen: true }));
  else if (gapState.category) groups = groupByCategory(list).map((group) => ({ ...group, forceOpen: true }));
  else groups = groupByCategory(list, !searching);
  const total = h("p", { class: "gl-total" }, searching ? `找到 ${list.length} 张` : `共 ${list.length} 张`);
  box.replaceChildren(...(gapBranchFilter ? [h("button",{type:"button",class:"gl-path-filter",title:"清除此分类",
    onclick:()=>{gapBranchFilter=null;renderGaps();}},gapBranchFilter.id+" ×")] : []), ...(list.length ? [total] : []), ...groups.map((group) => renderGapFold(group, searching)));
  if (!list.length) {
    box.append(h("div", { class: "empty" }, gapState.category === IGNORED ? "没有忽略的 GAP。"
      : gapState.all.length ? "没有符合条件的 GAP。" : "还没有 GAP。和 Iris 聊聊，每晚整理好的会出现在这里。"));
  }
  if (gapState.sheet != null) renderUnitSheet(); // 卡片开着：跟着刷新
}
$("#gap-search").addEventListener("input", renderGaps);

// 像侧装的齿轮一样上下拨。每 18px 一档，到边缘立即停，反向拨动即可退回。
function bindGapWheel(id, key, choices, allLabel) {
  const wheel = $(id + " .gl-wheel");
  let active = null, lastY = 0, remainder = 0, lastScroll = 0;
  function sync() {
    const options = choices();
    const index = Math.max(0, options.indexOf(gapState[key]));
    wheel.setAttribute("aria-valuemax", String(options.length - 1));
    wheel.setAttribute("aria-valuenow", String(index));
    wheel.setAttribute("aria-valuetext", options[index] || allLabel);
  }
  function select(delta) {
    const options = choices();
    const current = options.indexOf(gapState[key]);
    const next = Math.max(0, Math.min(options.length - 1, current + delta));
    if (current === next) return;
    gapState[key] = options[next];
    if (key === "category") keepDay();
    haptic("tick");
    renderGaps();
  }
  function turn(pixels) {
    if (pixels * remainder < 0) remainder = 0;
    remainder += pixels;
    const steps = Math.trunc(remainder / 18);
    if (steps) select(steps);
    remainder %= 18;
    wheel.style.setProperty("--wheel-offset", (remainder * 4 / 18) + "px");
  }
  wheel.addEventListener("pointerdown", e => {
    if (!e.isPrimary || e.button !== 0) return;
    e.stopPropagation();
    active = e.pointerId;
    lastY = e.clientY;
    remainder = 0;
    wheel.setPointerCapture(active);
  });
  wheel.addEventListener("pointermove", e => {
    if (active !== e.pointerId) return;
    turn(lastY - e.clientY);
    lastY = e.clientY;
  });
  wheel.addEventListener("lostpointercapture", () => {
    active = null;
    remainder = 0;
    wheel.style.removeProperty("--wheel-offset");
  });
  wheel.addEventListener("wheel", e => {
    if (e.ctrlKey || active !== null || !e.deltaY) return;
    e.preventDefault();
    if (e.timeStamp - lastScroll > 180) remainder = 0;
    lastScroll = e.timeStamp;
    const pixels = e.deltaMode === 0 ? e.deltaY : e.deltaY * 18;
    turn(Math.max(-18, Math.min(18, pixels)));
  }, { passive: false });
  wheel.addEventListener("keydown", e => {
    const delta = { ArrowUp: 1, ArrowDown: -1, Home: -Infinity, End: Infinity }[e.key];
    if (delta === undefined) return;
    e.preventDefault();
    select(delta);
  });
  return sync;
}
const syncGapDateWheel = bindGapWheel("#gap-date-ctl", "day", () => ["", ...cardDays().keys()], "全部日期");
const syncGapTypeWheel = bindGapWheel("#gap-type-ctl", "category", typeOptions, "全部类型");
// 换了类型，选中的那天如果在这一类里没有卡，就回到全部日期
function keepDay() {
  if (gapState.day && !cardDays().has(gapState.day)) gapState.day = "";
}

// 类型菜单：从图标下面弹出，一点就选
$("#gap-type-btn").addEventListener("click", () => {
  haptic("tick");
  const { count, ignored } = gapCounts();
  const close = () => { overlay.remove(); };
  const item = (c) => h("button", { type: "button", role: "menuitemradio", "aria-checked": String(gapState.category === c),
    class: gapState.category === c ? "on" : "", onclick: () => { gapState.category = c; keepDay(); close(); renderGaps(); } },
    h("i", { style: c && CAT_COLORS[c] ? `background:${CAT_COLORS[c]}` : "" }), c || "全部类型",
    h("small", {}, String(c === IGNORED ? ignored : count(c))));
  const rect = $("#gap-type-ctl").getBoundingClientRect();
  const menu = h("div", { class: "gl-menu", role: "menu", style: `top:${rect.bottom + 8}px;right:${Math.max(12, innerWidth - rect.right)}px` },
    ...typeOptions().map(item));
  const overlay = h("div", { class: "gl-pop", onclick: (e) => { if (e.target === overlay) close(); } }, menu);
  document.body.append(overlay);
});

// 日历：屏幕中间弹出，有卡的日子下面一个点；点一天只看那天
$("#gap-date-btn").addEventListener("click", () => {
  haptic("tick");
  const days = cardDays();
  const latest = gapState.day || [...days.keys()][0] || todayKey();
  let month = latest.slice(0, 7);
  const overlay = h("div", { class: "gl-pop center", onclick: (e) => { if (e.target === overlay) overlay.remove(); } });
  const pick = (day) => { gapState.day = day; overlay.remove(); renderGaps(); };
  function draw() {
    const [y, m] = month.split("-").map(Number);
    const first = new Date(y, m - 1, 1);
    const lead = (first.getDay() + 6) % 7; // 周一开头
    const total = new Date(y, m, 0).getDate();
    const cells = [];
    for (let i = 0; i < lead; i++) cells.push(h("span", {}));
    for (let d = 1; d <= total; d++) {
      const key = `${month}-${String(d).padStart(2, "0")}`;
      const n = days.get(key);
      cells.push(h("button", { type: "button", class: `${n ? "has" : ""}${key === gapState.day ? " on" : ""}${key === todayKey() ? " today" : ""}`,
        disabled: n ? null : "", "aria-label": n ? `${m} 月 ${d} 日，${n} 张` : `${m} 月 ${d} 日`, onclick: () => pick(key) },
        String(d), n ? h("i", {}) : null));
    }
    const shift = (delta) => { const t = new Date(y, m - 1 + delta, 1); month = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}`; draw(); };
    overlay.replaceChildren(h("div", { class: "gl-cal", role: "dialog", "aria-label": "选日期" },
      h("div", { class: "gl-cal-head" },
        h("button", { type: "button", "aria-label": "上个月", onclick: () => shift(-1) }, "‹"),
        h("strong", {}, `${y} 年 ${m} 月`),
        h("button", { type: "button", "aria-label": "下个月", onclick: () => shift(1) }, "›")),
      h("div", { class: "gl-cal-week" }, ..."一二三四五六日".split("").map((w) => h("span", {}, w))),
      h("div", { class: "gl-cal-grid" }, ...cells),
      h("div", { class: "gl-cal-foot" },
        h("button", { type: "button", onclick: () => pick("") }, "全部日期"),
        h("button", { type: "button", class: "primary", onclick: () => overlay.remove() }, "关闭"))));
  }
  draw();
  document.body.append(overlay);
});

// 按大类：大类 → 卡片，大类里按分类树的分支排，分支名只做一行淡淡的小标题
function groupByCategory(list, everyCategory = false) {
  const order = [...CATEGORIES, "其他"];
  const byCat = new Map(everyCategory && list.length ? CATEGORIES.map((c) => [c, []]) : []);
  for (const g of list) {
    const cat = order.includes(gapCategory(g)) ? gapCategory(g) : "其他";
    if (!byCat.has(cat)) byCat.set(cat, []);
    byCat.get(cat).push(g);
  }
  return [...byCat.keys()].sort((a, b) => order.indexOf(a) - order.indexOf(b)).map((cat) => {
    const gaps = byCat.get(cat);
    const branch = (g) => g.card?.leaf ? g.card.leaf.split(" / ")[0] : "未归类";
    gaps.sort((a, b) => (branch(a) === "未归类") - (branch(b) === "未归类") || branch(a).localeCompare(branch(b), "zh")
      || gapDay(b).localeCompare(gapDay(a)) || b.id - a.id);
    return { key: "cat:" + cat, title: cat, dot: CAT_COLORS[cat] || "#8c8590", gaps, section: branch };
  });
}

// 某一天：按对话段的先后，伴随和说错卡缩进挂在主卡下面
function groupByDay(list) {
  const days = new Map();
  for (const g of list) {
    const day = gapDay(g);
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(g);
  }
  return [...days.keys()].sort().reverse().map((day) => {
    const gaps = days.get(day).sort((a, b) => (a.card?.episode?.index ?? 999) - (b.card?.episode?.index ?? 999)
      || (ROLE_ORDER[a.card?.role] ?? 0) - (ROLE_ORDER[b.card?.role] ?? 0) || a.id - b.id);
    const date = new Date(`${day}T12:00:00`);
    return { key: "day:" + day, title: `${date.getMonth() + 1} 月 ${date.getDate()} 日`, sub: `周${WEEKDAYS[date.getDay()]}`,
      gaps, nest: true };
  });
}

function renderGapFold(group, searching) {
  if (!group.gaps.length) {
    return h("div", { class: "gl-fold gl-zero" }, h("div", { class: "gl-summary" },
      group.dot && h("i", { class: "gl-dot", style: `background:${group.dot}` }),
      h("span", { class: "gl-title" }, group.title), h("span", { class: "gl-num" }, "0")));
  }
  const open = searching || group.forceOpen || gapState.open.has(group.key);
  const rows = [];
  let lastSection = null;
  group.gaps.forEach((g, i) => {
    if (group.section) {
      const section = group.section(g);
      if (section !== lastSection) rows.push(h("div", { class: "gl-section" }, section));
      lastSection = section;
    }
    const prev = group.gaps[i - 1];
    const nested = !!(group.nest && g.card?.role && g.card.role !== "main" && prev && prev.card?.episode?.index === g.card?.episode?.index);
    rows.push(h("button", { type: "button", class: `gl-row${nested ? " nested" : ""}${g.status === "solved" ? " solved" : ""}`,
      onclick: () => openUnitSheet(g.unit.id, g.id) },
      h("span", { class: "gl-q" }, plainLine(g.card?.title || g.recall_question || unitLabel(g.unit)))));
  });
  const fold = h("details", { class: "gl-fold" },
    h("summary", {},
      group.dot && h("i", { class: "gl-dot", style: `background:${group.dot}` }),
      h("span", { class: "gl-title" }, group.title, group.sub && h("small", {}, group.sub)),
      h("span", { class: "gl-num" }, String(group.gaps.length))),
    h("div", { class: "gl-rows" }, ...rows));
  fold.open = open;
  fold.addEventListener("toggle", () => {
    if (searching || group.forceOpen) return;
    fold.open ? gapState.open.add(group.key) : gapState.open.delete(group.key);
  });
  return fold;
}

function openUnitSheet(unitId, gapId) {
  gapState.sheet = { unitId, gapId };
  haptic("tick");
  renderUnitSheet();
  sheetEl.querySelector(".sheet-panel").scrollTop = 0;
}
function renderUnitSheet() {
  const { unitId, gapId } = gapState.sheet;
  const gaps = gapState.all.filter((g) => g.unit.id === unitId);
  if (!gaps.length) return closeSheet();
  const selected = gaps.find((g) => g.id === gapId);
  const ordered = selected ? [selected, ...gaps.filter((g) => g !== selected)] : gaps;
  showSheet(h("div", { class: "gap-library-cards" }, ...ordered.map(renderLibraryGap)));
}

function renderLibraryGap(g) {
  const { card, encounters } = g;
  const category = gapCategory(g);
  const subtype = card?.subtype;
  const title = card?.title || unitLabel(g.unit);
  const content = card?.content ?? g.answer;
  const legacySource = encounters.findLast((e) => e.conversation_id) || encounters.findLast((e) => e.material);
  const source = card?.conversation_id !== undefined || card?.material !== undefined ? card : legacySource;
  const images = card?.images ?? [legacySource?.image_url || encounters.findLast((e) => e.image_url)?.image_url];
  const imageUrls = [...new Set(images.map((img) => typeof img === "string" ? img : img?.url).filter(Boolean))];
  const tools = h("div", { class: "unit-tools hidden", id: `gap-tools-${g.id}` });
  const more = h("button", { type: "button", class: "ghost more-btn", "aria-label": "卡片操作", title: "卡片操作",
    "aria-controls": tools.id, "aria-expanded": "false", onclick: () => {
      const isOpen = !tools.classList.toggle("hidden");
      more.setAttribute("aria-expanded", String(isOpen));
      if (isOpen) tools.replaceChildren(renderLibraryGapMenu(g, tools));
    } }, "⋯");
  const context = (source?.conversation_id || source?.material) && h("button", { type: "button", class: "gap-context", onclick: () => {
    if (source.conversation_id) openDay(source.conversation_id, source.message_id);
    else openMaterial(source.material.id, source.material.seg);
  } }, "查看原始语境 ›");
  const leaf = gapLeaf(g);
  const direction = gapDirection(g);
  const episode = card?.episode || {};
  return h("article", { class: "gap-library-card" },
    h("div", { class: "gap-library-type" }, h("i", { class: "gap-dot", style: `background:${CAT_COLORS[category] || "#8c8590"}` }),
      h("span", { class: "gl-path" }, [category, ...(leaf ? leaf.split(" / ") : [])].join(" · ")),
      direction && h("span", { class: "gl-dir" }, direction)),
    h("h3", {}, title),
    content && h("div", { class: "gap-library-content md" }, ...renderMarkdown(content)),
    episode.fix && h("p", { class: "gl-fix" }, "更正：" + episode.fix),
    episode.intent && h("p", { class: "gl-intent" }, `${gapDay(g).slice(5).replace("-", "/")} · ${episode.intent}`),
    imageUrls.length > 0 && h("div", { class: "gap-library-images" }, ...imageUrls.map((url, index) =>
      h("button", { type: "button", "aria-label": `查看图片 ${index + 1}`, onclick: (e) => openLightbox(url, e.currentTarget.querySelector("img")) },
        h("img", { src: url, alt: "", loading: "lazy" })))),
    h("div", { class: "gap-library-actions" }, context,
      h("button", { type: "button", class: "gap-discuss", onclick: () => discussGap(g) }, "继续聊"), more), tools);
}

// 「继续聊」：开一段围绕这个 GAP 的新会话，回到首页，Iris 先开口
async function discussGap(g) {
  if (state.sending) return toast("等 Iris 回答完再开新话题");
  unlockAudio();
  const conv = await api(`/api/gaps/${g.id}/discuss`, jsonBody("POST", {})).catch((err) => toast(err.message, 4000));
  if (!conv) return;
  closeSheet();
  await switchSession(conv.id, "home");
  startDiscussion(null, { discuss: true });
}

function renderLibraryGapMenu(g, area) {
  const actions = {
    observing: ["加入复习", "active"],
    active: ["标为较稳定", "solved"],
    solved: ["重新学习", "active"],
  };
  const [action, status] = actions[g.status];
  return h("div", { class: "set-card" },
    setRow({ label: action, onclick: () => setGapStatus(g, status) }),
    setRow({ label: "编辑卡片", onclick: () => area.replaceChildren(renderGapEditor(g, area)) }),
    setRow({ label: "管理单元", onclick: () => area.replaceChildren(renderUnitMenu(g, area)) }),
    setRow({ label: "删除", danger: true, onclick: () => deleteGap(g) }));
}

function renderUnitMenu(g, area) {
  const { unit } = g;
  const open = (...nodes) => area.replaceChildren(...nodes);
  return h("div", { class: "set-card" },
    setRow({ label: "返回卡片操作", onclick: () => open(renderLibraryGapMenu(g, area)) }),
    setRow({ label: "改名", onclick: () => open(...renderUnitTools(unit)) }),
    setRow({ label: "合并到…", onclick: () => open(renderMergePicker(unit)) }),
    setRow({ label: unit.ignored ? "取消忽略" : "忽略", sub: unit.ignored ? null : "以后随口一问、顺带指出的小错不再记录",
      onclick: () => patchUnit(unit, { ignored: !unit.ignored }, unit.ignored ? "已取消忽略" : "已忽略，可以在“已忽略”里找回") }),
    unit.possible_dup_of && setRow({ label: `合并到「${unit.possible_dup_display}」`,
      onclick: () => mergeUnit(unit, unit.possible_dup_of, unit.possible_dup_display) }),
    unit.possible_dup_of && setRow({ label: "标记为不重复",
      onclick: () => patchUnit(unit, { not_duplicate: true }, "已标记为不重复") }));
}

// ---------- 底部卡片：页面里点开看详情，不跳页 ----------
const sheetEl = h("div", { id: "app-sheet", class: "hidden", role: "dialog" },
  h("div", { class: "sheet-scrim", onclick: () => closeSheet() }),
  h("div", { class: "sheet-panel" }, h("button", { class: "sheet-close", type: "button", "aria-label": "关闭", onclick: () => closeSheet() }, "×"),
    h("div", { class: "sheet-body" })));
document.body.append(sheetEl);
let sheetOpening = false, sheetFrame = 0, sheetCloseTimer = 0, sheetUnit = null;
sheetEl.addEventListener('pointerdown', e => {
  if (!e.isPrimary || !e.target.closest('.sheet-panel') || sheetEl.classList.contains('open')) return;
  clearTimeout(sheetCloseTimer); cancelAnimationFrame(sheetFrame); sheetOpening=false;
  gapState.sheet = sheetUnit;
  sheetEl.classList.add('open');
},true);
function showSheet(...nodes) {
  sheetUnit = gapState.sheet;
  clearTimeout(sheetCloseTimer);
  cancelAnimationFrame(sheetFrame);
  sheetEl.querySelector(".sheet-body").replaceChildren(...nodes.filter(Boolean));
  if (sheetEl.classList.contains("hidden")) {
    sheetEl.classList.remove("hidden");
    // 逻辑上已经打开：首帧展开动画前按返回也能立即取消。
    sheetOpening = true;
    sheetFrame = requestAnimationFrame(() => {
      sheetOpening = false;
      sheetEl.classList.add("open");
    });
  } else {
    sheetOpening = false;
    sheetEl.classList.add("open"); // 正在退场时重开，取消旧定时器并恢复可见。
  }
}
function closeSheet() {
  // 动画仍在退场不等于还开着；下一次返回应该交给下面的页面。
  if (!sheetOpening && !sheetEl.classList.contains("open")) return false;
  cancelAnimationFrame(sheetFrame);
  sheetOpening = false;
  gapState.sheet = null;
  sheetEl.classList.remove("open");
  clearTimeout(sheetCloseTimer);
  sheetCloseTimer = setTimeout(() => { sheetUnit=null;sheetEl.classList.add("hidden"); }, 320);
  return true;
}

function renderUnitTools(unit) {
  const display = h("input", { value: unit.display });
  const sense = h("input", { value: unit.sense || "", placeholder: "如：师范" });
  const save = () => patchUnit(unit, { display: display.value, sense: unit.type === "word" ? sense.value : undefined }, "已保存");
  return [
    h("div", { class: "edit-row" },
      h("label", {}, "名称 ", display),
      unit.type === "word" && h("label", {}, "义项 ", sense)),
    h("div", { class: "actions" }, h("button", { class: "primary", onclick: save }, "保存名称")),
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
  if (!(await chooseDialog(`把「${unitLabel(unit)}」合并到「${intoLabel}」？\n\n两边的遭遇和复习记录合在一起，同类型的卡片合成一张，复习进度取较慢的一边。合并后保留「${intoLabel}」这个名称。`,
    [{ label: "合并", value: true, class: "primary" }, { label: "取消", value: null }]))) return;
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

function renderGapEditor(g, area) {
  const fields = {
    card_title: h("input", { value: g.card?.title || unitLabel(g.unit) }),
    card_content: h("textarea", { class: "answer-input", rows: "3" }, g.card?.content ?? g.answer),
    card_category: h("select", {}, ...CARD_CATEGORIES.map((t) => h("option", { value: t, selected: t === gapCategory(g) ? "" : null }, t))),
    recall_question: h("textarea", { class: "answer-input", rows: "2" }, g.recall_question),
    answer: h("textarea", { class: "answer-input", rows: "3" }, g.answer),
    category: h("select", {}, ...CATEGORIES.map((t) => h("option", { value: t, selected: t === g.category ? "" : null }, t))),
    label: h("select", {}, ...LABELS.map((t) => h("option", { value: t, selected: t === g.label ? "" : null }, t))),
  };
  const original = Object.fromEntries(Object.entries(fields).map(([key, input]) => [key, input.value]));
  const save = async () => {
    const changed = Object.fromEntries(Object.entries(fields)
      .filter(([key, input]) => input.value !== original[key])
      .map(([key, input]) => [key, input.value]));
    if (!Object.keys(changed).length) return area.replaceChildren(renderLibraryGapMenu(g, area));
    let res;
    try {
      res = await api(`/api/gaps/${g.id}`, jsonBody("PATCH", changed));
    } catch (e) {
      return toast(e.message, 4000);
    }
    toast(res.merged ? "这个单元已经有同类的卡片，已经合成一张" : "已保存");
    if (gapState.sheet?.gapId === g.id) gapState.sheet.gapId = res.id;
    loadGaps();
  };
  return h("div", { class: "editor" },
    h("div", { class: "edit-row" }, h("label", {}, "标题 ", fields.card_title)),
    h("label", {}, "正文", fields.card_content),
    h("div", { class: "edit-row" }, h("label", {}, "类别 ", fields.card_category)),
    h("details", { class: "gap-review-options" }, h("summary", {}, "复习设置"),
      h("label", {}, "回忆问题", fields.recall_question), h("label", {}, "复习答案", fields.answer),
      h("div", { class: "edit-row" }, h("label", {}, "复习类别 ", fields.category), h("label", {}, "卡在哪 ", fields.label))),
    h("div", { class: "actions" },
      h("button", { class: "primary", onclick: save }, "保存"),
      h("button", { onclick: () => area.replaceChildren(renderLibraryGapMenu(g, area)) }, "取消")));
}

async function setGapStatus(g, status) {
  await api(`/api/gaps/${g.id}`, jsonBody("PATCH", { status }));
  toast(`已设为${STATUS_NAMES[status]}`);
  loadGaps();
}

async function deleteGap(g) {
  if (!(await chooseDialog(`删除「${g.unit.display}（${g.category} · ${g.label}）」及其所有遭遇记录？`,
    [{ label: "删除", value: true, class: "btn-danger" }, { label: "取消", value: null }]))) return;
  await api(`/api/gaps/${g.id}`, { method: "DELETE" });
  loadGaps();
}

// ---------- 复习 ----------

const VERDICTS = { pass: "✅ 通过", partial: "🟡 基本通过", fail: "❌ 未通过" };
const ANSWERABLE = ["不会用", "说错写错", "听不出"]; // 默认要作答、由 AI 判卷的卡片

function describeDue(gap) {
  if (gap.status === "solved") return "较稳定 🎉";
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
        h("button", { onclick: () => markSolved(gap, next) }, "较稳定")));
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
  toast(res.gap.status === "solved" ? `「${gap.unit.display}」已经较稳定，之后会低频回顾` : `下次复习：${describeDue(res.gap)}`);
  next();
}

async function markSolved(gap, next) {
  await api(`/api/gaps/${gap.id}`, jsonBody("PATCH", { status: "solved" }));
  toast(`「${gap.unit.display}」较稳定，之后会低频回顾`);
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

// 回答最后一段的拓展（单独一行“拓展：”开头）：折叠起来，语音不读。和 app/markers.py 的 EXTRA 一致
const EXTRA_RE = /(?:^|\n)[ \t>#*]*(?:【拓展】|拓展[ \t]*(?:\*\*)?[ \t]*(?:[:：]|(?=\n)))/;
function splitExtra(text) {
  const m = (text || "").match(EXTRA_RE);
  if (!m) return [(text || "").trim(), ""];
  return [text.slice(0, m.index).trim(), text.slice(m.index + m[0].length).trim()];
}
function renderReply(text) {
  const [main, extra] = splitExtra(text);
  return [...renderMarkdown(main),
    extra && h("details", { class: "extra", ...(extraOpenByDefault() ? { open: "" } : {}) },
      h("summary", {}, h("span", { class: "x-show" }, "拓展"), h("span", { class: "x-hide" }, "收起")), ...renderMarkdown(extra))].filter(Boolean);
}
// 设置里的「拓展默认展开」（存在这台设备上）
function extraOpenByDefault() {
  try { return localStorage.getItem("extraOpen") === "1"; } catch { return false; }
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
  const plain = stripMarkdown(splitExtra(text)[0]); // 拓展段不读
  if (state.status.tts !== "server") return replayMessage({text:plain});
  stopPlayback();
  const turn = ++speech.turn;
  const r = (reading = { btn, label: btn?.textContent, turn, ctrl: new AbortController() });
  if (btn) btn.textContent = "⏹ 停止";
  let got = false;
  let completed = false;
  pcm.streaming = true;
  try {
    const res = await fetch("/api/tts/stream", { ...jsonBody("POST", { text: plain }), signal: r.ctrl.signal });
    if (!res.ok) throw new Error("server tts unavailable");
    await readEvents(res, (ev) => {
      if (ev.type === "cached") {
        got = true;
        completed = true; // 缓存接口只发 cached，没有后续 done。
        enqueueSpeech({ url: ev.audio_url }, turn);
      } else if (ev.type === "pcm") {
        got = true;
        playPcm(ev.data, ev.rate, turn);
      } else if (ev.type === "done") {
        completed = true;
      } else if (ev.type === "error") {
        throw new Error(ev.detail);
      }
    });
    if (!completed) throw new Error("语音连接中断");
  } catch {
    // 服务端合成失败时退回设备朗读；用户自己点了停止就不读了
    if (!got && !r.ctrl.signal.aborted && reading === r) enqueueSpeech({text:plain}, turn);
    else if (got && !r.ctrl.signal.aborted && reading === r && turn > speech.muted)
      toast("语音中断了，可以点重播；文字内容已保留", 5000);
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
  resumeAfterReplay(turn);
}

// ---------- 对话：流式发送 ----------

const nearBottom = () => window.innerHeight + window.scrollY >= document.body.scrollHeight - 160;

async function readEvents(res, onEvent) {
  return window.SaturnTransport.readEvents(res, onEvent);
}

function setSending(on) {
  state.sending = on;
  updateBar();
  updateActionBtn();
}

// 发一条消息（文字、截图、语音输入可以一起发）：先显示自己的消息，AI 回答边生成边显示；失败时可以重试
async function sendText(text, image = null, audio = null, { check = true, spoken = false, materials = [] } = {}) {
  if (state.sending) return toast("等 AI 回答完再发");
  const unified=!!state.status.unified_audio, seq=state.sendSeq=(state.sendSeq||0)+1;
  const owns=()=>seq===state.sendSeq;
  let audioTurn=null,nativeReceived=false;
  if(unified&&spoken){stopPlayback();audioTurn=++speech.turn;}
  const callIntent=voiceIntent;
  const images = Array.isArray(image) ? image : image ? [image] : []; // 一次最多 3 张截图
  const first = !$("#messages .msg");
  setSending(true);
  let convId;
  try {
    convId = await ensureConversation(); // 新对话：发第一条消息时才创建
  } catch (err) {
    setSending(false);
    return toast(err.message, 5000);
  }
  let userEl = appendMessage({ role: "user", text, image_urls: images.map((f) => URL.createObjectURL(f)),
    audio_url: audio ? URL.createObjectURL(audio) : null, materials });
  captionYou(text, images, materials); // 首页上也显示这一问
  captionAi("");
  const homeTurn = $("#vs-ai")?.closest?.(".vs-turn");
  let saved = null; // 服务器存好的这条消息
  let heard = audio ? h("div", { class: "muted" }, "识别中…") : null;
  if (heard) userEl.append(heard);
  const aiEl = h("div", { class: "msg assistant" }, h("span", { class: "muted" }, "思考中…"));
  $("#messages").append(aiEl);
  scrollToBottom();

  const form = new FormData();
  form.append("text", text);
  images.forEach((f) => form.append("images", f, f.name || "screenshot.jpg"));
  if (materials.length) form.append("materials", materials.map((m) => m.id).join(","));
  if (audio) form.append("audio", audio, "speech.wav");
  if (!check) form.append("check", "false");
  if (spoken) form.append("voice", "true"); // 通话中发的：用实时模型出原声；不在通话时用文字模型
  if (Listen.pos() != null) form.append("pos", String(Listen.pos())); // 精听：停在哪
  if (Listen.state()) form.append("listen", Listen.state()); // 视频窗展开 / 收起着
  let reply = "", completed = false, reportedError = false;
  try {
    const res = await fetch(`/api/conversations/${convId}/messages/stream`, { method: "POST", body: form });
    if (res.status === 401) return (location.href = "/login");
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `请求失败（${res.status}）`);
    }
    await readEvents(res, (ev) => {
      if(ev.type==='learning_note'){
        const m=ev.message;
        const line=homeTurn?.querySelector('.vs-line.ai');
        if(line?.isConnected && +line.dataset.messageId===m.id && +(line.dataset.messageRevision||0)===(m.revision||0)){
          finishCaptionTurn(homeTurn,m);
        }
        const old=document.querySelector(`#messages .msg[data-message-id="${m.id}"]`);
        if(old && +(old.dataset.messageRevision||0)===(m.revision||0))old.replaceWith(buildMessage(m,{spoken:!!m.audio_url}));
        return;
      }
      if (ev.type === "correction" && saved) { // 纠错可能在回答之后才到，那时已经能发下一句了：照样画到这一句上
        const el = buildMessage({ ...saved, text: ev.text, correction: ev.correction });
        if (userEl.isConnected) userEl.replaceWith(el);
        userEl = el;
        heard = null;
        const line = homeTurn?.querySelector(".vs-line.you");
        if (line?.isConnected && +line.dataset.messageId === saved.id) {
          line.replaceChildren(...[thumbsOf(images), materialChips(materials), h("span", {}, ...renderCorrected(ev.text, ev.correction))].filter(Boolean));
          line.dataset.raw = ev.text;
        }
        if (owns()) (ev.correction?.edits || []).filter((e) => e.type === "error").forEach((e) => Iris.markError(e.original));
        return;
      }
      if(!owns())return;
      if(ev.type==='native_audio'){
        nativeReceived=true;
        if(spoken&&audioTurn===speech.turn)pcm.streaming=true;
      }else if(ev.type==='pcm'){
        if(spoken && audioTurn===speech.turn)playPcm(ev.data,ev.rate,audioTurn);
      }else if (ev.type === "user") {
        saved = ev.message;
        userEl.dataset.messageId = saved.id;
        if (homeTurn) bindCaptionMessage(homeTurn, saved);
      } else if (ev.type === "delta") {
        reply += ev.text;
        const stick = nearBottom();
        aiEl.replaceChildren(h("div", { class: "md" }, ...renderReply(reply)));
        captionAi(reply);
        if (stick) scrollToBottom();
      } else if (ev.type === "transcript" && heard) {
        heard.textContent = ev.text || "（没识别出文字，AI 照样听了原声）";
        heard.className = ev.text ? "" : "muted";
      } else if (ev.type === "done") {
        completed = true;
        aiEl.replaceWith(buildMessage(ev.message,{spoken:!!ev.message.audio_url}));
        if (homeTurn) bindCaptionMessage(homeTurn, ev.message);
        captionAi(ev.message.text, ev.message.markers);
        if (spoken && !reportedError && !nativeReceived && !unified) readAloud(ev.message.text);
        if (!unified) setSending(false); // 回答完了就能接着说；迟到的纠错照样会补上
        if(unified){
          setSending(false);
          // 通话中打字问的：答完马上让通话那边重读历史，接下来开口说“再举个例子”也接得上
          if(state.awake&&liveVoice?.ready)liveVoice.context({pos:Listen.pos(),listen:Listen.state()});
          if(audioTurn===speech.turn){pcm.streaming=false;checkIdle();}
          void playbackIdle().then(()=>{
            if(owns() && callIntent===voiceIntent && hc.mode==="call" && hc.pausedHf && !hc.refs.length && !document.body.classList.contains('composing')){
              hc.pausedHf=false;if(state.awake&&hf.on&&!hf.userMuted)unmuteMic();
            }
          });
        }
        if (ev.message.markers?.length) { // 打字时 Iris 也能放原声：算新的一轮，免得被当成已打断的
          const turn = ++speech.turn;
          ev.message.markers.forEach((mk) => handleMarker(mk, turn));
        }
        state.pending = true;
        setTopbar();
      } else if (ev.type === "error") {
        if (!reply) throw new Error(ev.detail);
        // 服务端会继续发迟到的转写、纠错和保存结果，业务错误不能提前取消收尾。
        if (!reportedError) toast(`回答中断了：${ev.detail}`, 5000);
        reportedError = true;
      }
    });
    if (!completed && !reportedError) throw new Error("回答中断了，请重试；已生成的文字已保留");
    if (first) {
      refreshTitleLater(convId);
      loadConversations();
    }
  } catch (err) {
    if (!reply && isNoSpeech(err)) {
      aiEl.remove();
      userEl.remove(); // 没人说话：这条语音不留，重说就行
      $("#vs-ai")?.closest(".vs-turn")?.remove();
    } else if (!reply) {
      aiEl.remove();
      heard?.remove();
      markFailed(userEl, text, image, audio, check);
      failTurn(err, () => { userEl.remove(); sendText(text, image, audio, { check, spoken }); });
    }
    if (!reportedError && (currentPage !== "home" || reply)) toast(err instanceof TypeError ? "网络断了" : err.message, 3500);
  } finally {
    if(owns())setSending(false);
    if(audioTurn===speech.turn){pcm.streaming=false;checkIdle();}
    if(unified&&!completed&&owns()&&callIntent===voiceIntent&&!hc.refs.length&&hc.mode==="call"&&hc.pausedHf&&!document.body.classList.contains('composing')){
      hc.pausedHf=false;if(state.awake&&hf.on&&!hf.userMuted)unmuteMic();
    }
    void resumeLiveAfterImage();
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

// ---------- 记录过的 GAP：从资料页、历史里跳过去 ----------

function openGapFromRecord(g) {
  openGapDetail(g.gap_id);
}

// ---------- 登录 ----------

async function logout(allDevices) {
  const ok = await chooseDialog(allDevices
    ? "退出所有设备？\n\n所有手机、电脑上的登录都会失效，包括这一台，大家都要重新输入访问密码。"
    : "退出登录？", [{ label: allDevices ? "全部退出" : "退出", value: true, class: "btn-danger" }, { label: "取消", value: null }]);
  if (!ok) return;
  sleepIris();
  stopPlayback();
  cancelDictation();
  hc.messageRefs.length = hc.callRefs.length = 0;
  renderRefs();
  $("#hc-input").value = "";
  try {
    await api(state.status.accounts ? '/api/account/logout' : `/api/logout${allDevices ? "?all_devices=true" : ""}`, { method: "POST" });
  } catch (err) { toast(err.message, 4000); return; }
  try { localStorage.setItem('accountChanged', String(Date.now()) + Math.random()); } catch {}
  location.replace("/login");
}

// ---------- 库状态：日历 ----------

const cal = { month: null };
const DAY_DOT = { done: "done", pending: "pending", failed: "pending", running: "running" };

function describeDay(d) {
  if (d.status === "running") return "正在整理…";
  if (d.status === "failed") return `整理失败${d.gaps ? ` · 已入库 ${d.gaps} 个 GAP` : ""}`;
  if (d.status === "pending") return `还有 ${d.pending} 条消息没整理${d.gaps ? ` · 已入库 ${d.gaps} 个 GAP` : ""}`;
  return d.gaps ? `已入库 ${d.gaps} 个 GAP` : "已整理，这天没有新的 GAP";
}

async function loadLibrary(month = cal.month) {
  const res = await api(`/api/library/calendar${month ? `?month=${month}` : ""}`).catch((err) => toast(err.message, 4000));
  if (!res) return;
  cal.month = res.month;
  const [y, m] = res.month.split("-").map(Number);
  $("#cal-title").textContent = `${y} 年 ${m} 月`;
  const byDay = new Map(res.days.map((d) => [d.day, d]));
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7; // 周一开头
  const cells = ["一", "二", "三", "四", "五", "六", "日"].map((w) => h("div", { class: "cal-w" }, w));
  for (let i = 0; i < lead; i++) cells.push(h("div", { class: "cal-cell blank" }));
  for (let d = 1; d <= new Date(y, m, 0).getDate(); d++) {
    const key = `${res.month}-${String(d).padStart(2, "0")}`;
    const info = byDay.get(key);
    cells.push(h("button", {
      type: "button", class: `cal-cell ${info ? DAY_DOT[info.status] : ""}${key === res.today ? " today" : ""}`,
      disabled: info ? null : "", title: info ? describeDay(info) : null, onclick: () => info && showDayInfo(info),
    }, h("span", { class: "cal-d" }, d), info && h("span", { class: "cal-n" }, info.status === "running" ? "…" : info.gaps)));
  }
  $("#calendar").replaceChildren(...cells);
  $("#cal-detail").replaceChildren();
}

function shiftMonth(delta) {
  const [y, m] = cal.month.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  loadLibrary(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
}
$("#cal-prev").addEventListener("click", () => shiftMonth(-1));
$("#cal-next").addEventListener("click", () => shiftMonth(1));

function showDayInfo(d) {
  const red = d.status === "pending" || d.status === "failed";
  $("#cal-detail").replaceChildren(h("div", { class: "card day-card" },
    h("b", {}, d.title), h("div", { class: "muted" }, describeDay(d)),
    d.error && h("div", { class: "muted" }, `原因：${d.error}`),
    h("div", { class: "actions" },
      red && h("button", { class: "primary", onclick: () => retryDay(d) }, d.status === "failed" ? "重新整理" : "现在整理"),
      h("button", { onclick: () => openDay(d.conversation_id) }, "查看这天的对话"),
      d.gaps > 0 && h("button", { onclick: () => showPage("gaps") }, "去 GAP 库"))));
}

async function retryDay(d) {
  try {
    await api(`/api/days/${d.day}/organize`, { method: "POST" });
  } catch (err) {
    return toast(err.message, 4000);
  }
  toast("开始整理，好了日历会变绿");
  for (const wait of [1500, 5000, 15000]) setTimeout(() => currentPage === "library" && loadLibrary(), wait);
  loadLibrary();
}

// ---------- 历史：按天 ----------

let historyRequest = 0;
async function loadHistory() {
  const request = ++historyRequest, epoch = navigationEpoch;
  state.dayTitle = null;
  $("#day-view").classList.add("hidden");
  setTopbar();
  $("#day-list").classList.remove("hidden");
  const days = await api("/api/sessions").catch((err) => toast(err.message, 4000));
  if (!days || request !== historyRequest || epoch !== navigationEpoch || currentPage !== "history") return;
  $("#day-list").replaceChildren(
    h("li", { class: "day-new", onclick: newSession }, h("div", {}, "＋ 新对话")),
    ...days.map((d) => h("li", { onclick: () => openDay(d.conversation_id),
      oncontextmenu: (e) => { e.preventDefault(); renameSession(d.conversation_id, d.title); } },
    h("div", {}, sessionLabel(d)),
    h("div", { class: "sub" }, d.topic || ""))));
  if (!days.length) $("#day-list").append(h("div", { class: "empty" }, "还没聊过。回到 Iris，点一下她就能开始。"));
}

// 点开一个会话：切过去接着聊（打字页）。从 GAP 跳到原话（带 messageId）只打开查看，不切换现在的会话
async function openDay(convId, messageId = null) {
  // 历史里点一个会话：回到首页的对话界面接着聊（和打开 App 看到的是同一个界面）
  if (currentPage !== "grouped-review") state.dayFromReview = false;
  if (messageId == null) {
    historyRequest++;
    return convId === state.convId ? showPage("home") : switchSession(convId, "home");
  }
  state.dayTitle = null;
  if (currentPage !== "history") showPage("history", { messageId });
  else setTopbar();
  const request = ++historyRequest, epoch = navigationEpoch;
  $("#day-list").classList.add("hidden");
  const view = $("#day-view");
  view.classList.remove("hidden");
  setTopbar();
  const loading = h("div", { "aria-busy": "true" });
  view.replaceChildren(loading);
  let conv;
  try { conv = await withSkeleton(loading, 3, api(`/api/conversations/${convId}`)); }
  catch (err) {
    if (request === historyRequest && epoch === navigationEpoch) { toast(err.message, 4000); loadHistory(); }
    return;
  }
  if (request !== historyRequest || epoch !== navigationEpoch || currentPage !== "history") return;
  state.dayTitle = conv.title;
  state.dayConv = convId;
  state.dayMsg = messageId;
  setTopbar();
  view.replaceChildren(
    h("p", { class: "muted day-note" }, h("span", {}, "这是以前的对话。"),
      h("button", { type: "button", class: "ghost", onclick: () => switchSession(convId, "home") }, "接着聊")),
    h("div", { class: "day-messages" },
      ...conv.messages.map((m) => buildMessage(m, { spoken: m.role === "assistant" && !!m.audio_url }))));
  findConversationSource(view, messageId)?.scrollIntoView({ block: "center", behavior: "instant" });
}

// ---------- 设置：一条一条的分组列表（大厂 App 那样）；复杂的（账号、人设、关于我）点进去编辑 ----------

const VERSION_SOURCES = { user: "我改的", ai: "Iris 整理时更新", restore: "退回" };
const SETTINGS_VIEWS = { guide: "上手指南", account: "账号", agent: "人设与教学原则", profile: "关于我", trash: "垃圾箱" };
// view：现在看的是哪个子页（null = 列表）；drafts：没保存的修改，离开子页也先留着，回来接着改
const setUI = { view: null, mem: null, edge: null, drafts: {}, epoch: 0 };
const MEM_FIELDS = { agent: ["agent"], profile: ["profile_user", "profile_ai"] };

const chevron = () => h("span", { class: "set-chev", "aria-hidden": "true" });
// 一行：左边名字（下面可带一行小字），右边是当前值 / 开关 / 箭头
function setRow({ label, sub, value, onclick, control, danger }) {
  return h("button", { type: "button", class: `set-row${danger ? " danger" : ""}`, onclick, role: control ? "switch" : null,
    "aria-checked": control ? String(control.on) : null },
    h("span", { class: "set-text" }, h("span", { class: "set-label" }, label), sub && h("span", { class: "set-sub" }, sub)),
    value != null && h("span", { class: "set-value" }, value),
    control ? h("span", { class: "set-switch", "aria-hidden": "true" }) : !danger && chevron());
}
const setGroup = (title, ...rows) => h("section", { class: "set-group" }, title && h("h4", {}, title), h("div", { class: "set-card" }, ...rows));
// 开关：点了马上变样子，再去真正改设置；改失败就弹回来
function setSwitch(label, sub, on, apply) {
  const row = setRow({ label, sub, control: { on }, onclick: async () => {
    const next = row.getAttribute("aria-checked") !== "true";
    row.setAttribute("aria-checked", String(next));
    haptic("tick");
    if ((await apply(next)) === false) row.setAttribute("aria-checked", String(!next));
  } });
  return row;
}

async function loadSettings() {
  const epoch = ++setUI.epoch;
  if (setUI.view) {
    setUI.view = null;
    renderSettings(); // 返回列表时立即交还标题和内容，后台刷新沿用这份列表。
  }
  const [mem, edge] = await withSkeleton($("#settings"), 6, Promise.all([api("/api/memory").catch((err) => (toast(err.message, 4000), null)),
    nativeEdgeSupported ? irisPlugin().edge().catch(() => null) : null]));
  if (!mem || epoch !== setUI.epoch || currentPage !== "settings") return;
  Object.assign(setUI, { mem, edge });
  if (!setUI.view) renderSettings();
  else {
    // A warm list may already have opened an editor while this request was in flight.
    for (const field of document.querySelectorAll("#settings textarea[data-memory-field]")) {
      const key = field.dataset.memoryField, value = mem[key] ?? "";
      if (key in setUI.drafts || field.value === value) continue;
      const { selectionStart, selectionEnd, selectionDirection, scrollTop } = field;
      field.value = value;
      field.setSelectionRange(selectionStart, selectionEnd, selectionDirection);
      field.scrollTop = scrollTop;
    }
  }
  // 安卓 App 里：显示装的是哪个版本
  if (!appVersion) irisPlugin()?.appInfo?.().then((r) => {
    if (r?.version) { appVersion = r.version; $("#app-version") && ($("#app-version").textContent = appVersionText()); }
  }).catch(() => {});
}

function renderSettings(dir = 0) {
  const view = setUI.view;
  const box = $("#settings");
  box.replaceChildren(view ? renderSettingsSub(view) : renderSettingsList());
  setTopbar();
  if (dir) presentSubpage();
}

function renderSettingsList() {
  const st = state.status, edge = setUI.edge;
  const name = st.username || "";
  return h("div", { class: "set-list" },
    st.auth && h("div", { class: "set-card set-account" }, setRow({
      label: h("span", { class: "set-who" }, h("span", { class: "set-avatar", "aria-hidden": "true" }, (name[0] || "S").toUpperCase()),
        h("span", {}, name || "已登录")),
      onclick: () => openSettingsView("account") })),
    setGroup("开始", setRow({ label: "上手指南", sub: "Saturn 是怎么工作的", onclick: () => openSettingsView("guide") }),
      setRow({ label: "更新记录", sub: "每次更新了什么", onclick: () => showReleaseSheet(RELEASES, "更新记录") })),
    setGroup("Iris",
      setRow({ label: "人设与教学原则", sub: "Iris 每次对话都会读到", onclick: () => openSettingsView("agent") }),
      setRow({ label: "关于我", sub: "你写的，和 Iris 观察到的", onclick: () => openSettingsView("profile") })),
    setGroup("回答",
      setSwitch("拓展默认展开", "关着时，回答下面的拓展点一下才展开", extraOpenByDefault(), (on) => {
        try { localStorage.setItem("extraOpen", on ? "1" : "0"); } catch {}
        document.querySelectorAll("details.extra").forEach((d) => { d.open = on; });
      })),
    setGroup("通话",
      setSwitch("显示字幕和回答卡片", "关掉时只听不看，练听力", state.captions, (on) => {
        state.captions = on;
        try { localStorage.setItem("captions", on ? "1" : "0"); } catch {}
      }),
      edge && setSwitch("边缘条", "回到桌面时留在屏幕右边，向内滑可截图问", edge.enabled, async (on) => {
        try {
          await irisPlugin().edge({ enabled: on });
          if (on && !(await irisPlugin().overlay()).granted) await irisPlugin().requestOverlay();
          setUI.edge = { ...setUI.edge, enabled: on };
        } catch (err) { toast(err.message, 4000); return false; }
      })),
    setGroup("外观", // 深浅主题在功能栏左下角（太阳 / 月亮）
      setRow({ label: "Iris 醒来的样子", value: IRIS_STYLES.find(([k]) => k === irisStyle())?.[1], onclick: pickIrisStyle })),
    setGroup("对话", setRow({ label: "垃圾箱", sub: "移入后保留七天，可恢复单条消息", onclick: () => openSettingsView("trash") })),
    PAGES.pronunciation && setGroup("应用", setRow({ label: "检查更新", onclick: checkAndroidUpdate })),
    h("p", { id: "app-version", class: "muted app-version" }, appVersionText()));
}
let appVersion = "";
const appVersionText = () => `Saturn English${appVersion ? ` ${appVersion}` : ""}`;

// App 壳只把「不是自己服务器」的链接交给系统默认浏览器。服务器是个 IP，
// 换成同一个 IP 的十进制写法，壳就认成外面的地址交出去，浏览器会还原成同一个地址（登录、证书都照旧）
function externalUrl(url) {
  const u = new URL(url);
  const ip = u.hostname.match(/^(\d+)\.(\d+)\.(\d+)\.(\d+)$/);
  if (!ip) return "googlechrome://navigate?url=" + url;
  const host = ip.slice(1).reduce((a, b) => a * 256 + Number(b), 0);  // 不能用 u.hostname= ，URL 会立刻改回点分写法
  return `${u.protocol}//${host}${u.port ? ":" + u.port : ""}${u.pathname}${u.search}`;
}

async function checkAndroidUpdate(event) {
  const row = event.currentTarget;
  row.disabled = true;
  try {
    const native = irisPlugin();
    const [release, installed] = await Promise.all([
      api("/api/pronunciation/android-release"),
      native && !appVersion ? native.appInfo().catch(() => null) : null
    ]);
    if (!row.isConnected || currentPage !== "settings") return;
    const version = appVersion || installed?.version;
    if (version && version.localeCompare(release.version, "en", {numeric:true}) >= 0) {
      toast(`当前版本 ${version}，已是最新版本`);
      return;
    }
    const url = new URL(release.url, location.origin).href;
    const action = await chooseDialog(native ?
      "会打开手机浏览器下载安装包，下载完点开覆盖安装，原来的数据都在。第一次如果浏览器要登录，用当前账号登录后回到这里再点一次「检查更新」，以后就不用再登录了。" :
      "下载后在 Android 手机上打开安装包，即可覆盖安装。",
      [{label:"取消", value:null}, ...(native ? [{label:"复制地址", value:"copy"}] : []),
        {label:native ? "用浏览器下载" : "下载安装包", value:"download", class:"primary"}],
      {title:`更新到 ${release.version}`});
    if (action === "copy") {
      try { await navigator.clipboard.writeText(url); toast("下载地址已复制，请在手机浏览器中打开"); }
      catch { await chooseDialog(h("input",{value:url, readonly:true, "aria-label":"下载地址", onclick:e=>e.target.select()}),
        [{label:"关闭",value:null}],{title:"长按复制下载地址"}); }
    } else if (action === "download") {
      location.href = native ? externalUrl(url) : url;
    }
  } catch { toast("暂时无法检查更新，请稍后重试"); }
  finally { row.disabled = false; }
}

// 底部弹出的单选：打勾的是现在用的，点一下就换、收起
function pickFrom(title, options, current, apply) {
  showSheet(h("h3", { class: "sheet-title" }, title), h("div", { class: "set-card" }, ...options.map(([key, name, sub]) =>
    h("button", { type: "button", class: "set-row", "aria-pressed": String(key === current), onclick: () => {
      haptic("tick");
      apply(key);
      closeSheet();
      if (currentPage === "settings" && !setUI.view) renderSettings();
    } }, h("span", { class: "set-text" }, h("span", { class: "set-label" }, name), sub && h("span", { class: "set-sub" }, sub)),
      h("span", { class: "set-check", "aria-hidden": "true" })))));
}
const pickIrisStyle = () => pickFrom("Iris 醒来的样子", IRIS_STYLE_INFO, irisStyle(), (key) => {
  try { localStorage.setItem("irisStyle", key); } catch {}
  Iris.setStyle(key);
});
const IRIS_STYLE_INFO = [["lamp", "雾中的光", "雾不收拢，深处亮起一盏光，跟着对话明暗、靠近"], ["ball", "凝成一团", "雾聚成一个球"]];

function openSettingsView(view) {
  rememberParentScroll();
  setUI.view = view;
  renderSettings(1);
}
// 退回列表。有没保存的修改先问一句
async function confirmSettingsBack() {
  const view = setUI.view;
  if (!view) return false;
  const dirty = (MEM_FIELDS[view] || []).filter((k) => k in setUI.drafts);
  if (dirty.length) {
    const act = await chooseDialog("修改还没保存", [{ label: "保存", value: "save", class: "primary" },
      { label: "不保存", value: "drop", class: "btn-danger" }, { label: "继续编辑", value: null }]);
    if (!act || setUI.view !== view) return false;
    if (act === "save" && !(await saveMemory(view))) return false;
    for (const k of dirty) delete setUI.drafts[k];
  }
  return true;
}
function settingsBack() {
  setUI.view = null;
  renderSettings();
  return true;
}

// 上手指南：产品理念、主要功能、怎么用。只讲大概；还没做完的标「施工中」
function renderGuide() {
  const go = (page, label) => h("button", { type: "button", class: "guide-go", onclick: () => showPage(page) }, label + " →");
  const wip = h("span", { class: "guide-wip" }, "施工中");
  const step = (n, title, text) => h("li", {}, h("b", {}, `${n} ${title}`), h("span", {}, text));
  const feature = (title, text, action, building) => h("section", { class: "guide-card" },
    h("h3", {}, title, building && wip.cloneNode(true)), h("p", {}, text), action);
  return h("div", { class: "set-sub-page guide" },
    h("section", { class: "guide-hero" },
      h("h2", {}, "和 Iris 聊天，Saturn 帮你记住不会的"),
      h("p", {}, "学英语最难的不是查到答案，而是下次还会忘。你只管像问朋友一样问 Iris；你卡住的地方（我们叫它 GAP），夜里自动整理成卡片，按遗忘规律提醒你复习。")),
    h("section", { class: "guide-card" }, h("h3", {}, "一天是这样过的"),
      h("ol", { class: "guide-steps" },
        step("①", "白天：问 Iris", "说话、打字、发截图都行，想到什么问什么。"),
        step("②", "夜里：自动整理", "凌晨 4 点算新的一天。前一天的对话会被整理成 GAP 卡，早上就能看到。"),
        step("③", "第二天：复习", "每天最多 20 张新卡。记得的，间隔越拉越长：3、7、15、30、90 天，之后就毕业了。"),
        step("④", "随时：看全貌", "在 GAP 库、图谱、土星里看自己都卡在哪。"))),
    feature("Iris", "首页就是 Iris。右上角的电话按钮直接通话；中间可以打字或按话筒说；左边 ＋ 能发截图。", go("home", "去找 Iris")),
    feature("GAP 库", "所有卡按六大类放好：单词、表达、语法、语音、语篇、语用。可以按日期、类型筛选，点开看答案和当时的来龙去脉。", go("gaps", "打开 GAP 库")),
    feature("图谱 · 土星", "把所有卡画成一张图，颜色是类别，同一段对话的卡连在一起；右上角能切到土星近景。按住日历按钮上下拨换日期，底部类别左右滑换类别。", go("graph", "打开图谱")),
    feature("复习", "先只看问题，自己想；点一下看答案。想起来了就往左划，下一张。没想起来点「还不熟」，过几张它会再来，直到你记住。问题旁的 ⓘ 能看这张卡的节奏，也能标「我已经会了」。上面的细条是今天的卡：颜色是类别，空一格是换了一天；点一下或按住拖，跳到那张。", go("grouped-review", "去复习")),
    feature("资料 · 历史对话", "上传的文章、录音放在「资料」；以前每天的对话在菜单的「历史对话」里。", go("materials", "打开资料")),
    feature("私教笔记", "在设置的「人设与教学原则」「关于我」里，写下你的目标和偏好，Iris 每次都会读到；她观察到的也会记在这里，你可以改。", null),
    h("section", { class: "guide-card" }, h("h3", {}, "手势"),
      h("ul", { class: "guide-list" },
        h("li", {}, "在一级页面点左上角 ☰ 打开菜单，也可以从左边缘稍靠里向右划。贴着屏幕边缘划是系统返回。"),
        h("li", {}, "复习：点一下看答案；左划下一张，右划回上一张"),
        h("li", {}, "图谱：双指缩放，拖动平移，点一个点看详情"))),
    h("section", { class: "guide-card" }, h("h3", {}, "还在做的", wip.cloneNode(true)),
      h("ul", { class: "guide-list" },
        h("li", {}, "用说的来回答复习卡"),
        h("li", {}, "这份指南本身：更详细的图文和手势演示"))));
}

function renderSettingsSub(view) {
  if (view === "guide") return renderGuide();
  if (view === "trash") return renderTrash();
  if (view === "account") return renderAccountView();
  const mem = setUI.mem;
  const field = (key, { label, hint, rows, placeholder }) => {
    const ta = h("textarea", { class: "set-input", rows: String(rows), "data-memory-field": key, "aria-label": label, placeholder },
      setUI.drafts[key] ?? mem[key] ?? "");
    ta.addEventListener("input", () => {
      if (ta.value === (mem[key] ?? "")) delete setUI.drafts[key]; else setUI.drafts[key] = ta.value;
      setTopbar();
    });
    return h("section", { class: "set-group" }, label && h("h4", {}, label), ta, hint && h("p", { class: "set-hint" }, hint));
  };
  if (view === "agent") return h("div", { class: "set-sub-page" },
    field("agent", { rows: 16, hint: "相当于 agent.md：每次对话 Iris 都会完整读到。保存后下一句起生效。" }),
    h("div", { class: "set-card" },
      setRow({ label: "历史版本", onclick: () => showMemVersions("agent") }),
      setRow({ label: "恢复默认", sub: "换成最初的内容，保存后才生效", onclick: () => {
        const ta = $("#settings textarea");
        ta.value = mem.agent_default;
        ta.dispatchEvent(new Event("input"));
        toast("已换成默认内容，点保存才生效");
      } })));
  return h("div", { class: "set-sub-page" },
    field("profile_user", { label: "我写的", rows: 5, placeholder: "比如：目标是明年出国交流；别纠正我的口音，除非影响理解",
      hint: "Iris 每次都会读到；整理时不会改动这部分。" }),
    field("profile_ai", { label: "Iris 观察到的", rows: 9,
      hint: "每次结束、整理完自动更新，约 500 字。写得不对可以直接改。" }),
    h("div", { class: "set-card" }, setRow({ label: "历史版本", sub: "Iris 观察到的，保留最近 30 版", onclick: () => showMemVersions("profile_ai") })));
}

function renderTrash() {
  const list = h("div", {}, h("p", { class: "muted" }, "正在读取…"));
  const box = h("div", { class: "set-sub-page" },
    h("p", { class: "set-hint" }, "每条消息自移入起保留七天，到期自动清除。已提炼的 GAP 保留。"), list);
  api('/api/trash').then(({messages}) => {
    if (!list.isConnected) return;
    list.replaceChildren(...messages.map(m => {
      const row = h('div', {class:'trash-entry', 'data-trash-id':m.id},
        h('div', {class:'trash-meta'}, `${m.role==='user'?'我':'Iris'} · ${m.created_at.replace('T',' ').slice(0,16)}`),
        h('p', {}, m.text || (m.image_urls.length ? '一条图片消息' : '一条语音或播放指令')),
        ...m.image_urls.map(src=>h('img',{src,alt:'消息图片'})),
        m.audio_url && h('audio',{src:m.audio_url,controls:'',preload:'none'}),
        h('div',{class:'trash-meta'}, `剩余 ${Math.max(1,Math.ceil(m.remaining_seconds/86400))} 天 · 到期 ${m.expires_at.replace('T',' ').slice(0,16)}`));
      const restore = h('button',{type:'button',onclick:async()=>{
        restore.disabled=true;
        try {
          const result=await api(`/api/trash/${m.id}/restore`,{method:'POST'});
          row.remove(); if (!list.children.length) list.append(h('p',{class:'muted'},'垃圾箱是空的'));
          if (result.conversation_id===state.convId && !state.sending) {
            const conv=await api(`/api/conversations/${state.convId}`);
            if (conv.id===state.convId && !state.sending) {
              $('#messages').replaceChildren(...conv.messages.map(message=>buildMessage(message)));
              renderStream(conv.messages);
            }
          }
          toast('已恢复到原来的位置');loadDrawerHistory();
        } catch(err){restore.disabled=false;toast(err.message,4000);}
      }},'恢复');
      row.append(restore); return row;
    }));
    if (!messages.length) list.append(h('p',{class:'muted'},'垃圾箱是空的'));
  }).catch(err=>{if(list.isConnected)list.replaceChildren(h('p',{class:'muted'},err.message));});
  return box;
}

function renderAccountView() {
  const st = state.status, name = st.username || "";
  return h("div", { class: "set-sub-page" },
    h("div", { class: "set-profile" }, h("span", { class: "set-avatar big", "aria-hidden": "true" }, (name[0] || "S").toUpperCase()),
      h("b", {}, name || "已登录")),
    h("div", { class: "set-card" },
      setRow({ label: "退出登录", danger: true, onclick: () => logout(false) }),
      !st.accounts && setRow({ label: "退出所有设备", sub: "所有手机、电脑上的登录都会失效", danger: true, onclick: () => logout(true) })));
}

// 子页右上角的“保存”：只有改过才出现
function settingsTopAction() {
  const view = setUI.view;
  if (!(MEM_FIELDS[view] || []).some((k) => k in setUI.drafts)) return null;
  return h("button", { class: "ghost top-btn top-save", onclick: () => saveMemory(view) }, "保存");
}
async function saveMemory(view) {
  try {
    for (const k of MEM_FIELDS[view].filter((key) => key in setUI.drafts)) {
      const r = await api(`/api/memory/${k}`, jsonBody("PUT", { content: setUI.drafts[k] }));
      setUI.mem[k] = r.content;
      delete setUI.drafts[k];
    }
    haptic("tick");
    toast("已保存");
    setTopbar();
    return true;
  } catch (err) {
    toast(err.message, 4000);
    return false;
  }
}

async function showMemVersions(key) {
  const list = await api(`/api/memory/${key}/versions`).catch((err) => toast(err.message, 4000));
  if (!list) return;
  showSheet(h("h3", { class: "sheet-title" }, key === "agent" ? "人设的历史版本" : "Iris 观察到的 · 历史版本"),
    !list.length && h("p", { class: "muted" }, "还没有历史版本"),
    ...list.map((v) => h("details", { class: "set-version" },
      h("summary", {}, `${v.created_at.slice(0, 16).replace("T", " ")} · ${VERSION_SOURCES[v.source] || v.source}`),
      h("pre", { class: "ver-text" }, v.content || "（空）"),
      h("button", { type: "button", onclick: async () => {
        const r = await api(`/api/memory/versions/${v.id}/restore`, { method: "POST" }).catch((err) => toast(err.message, 4000));
        if (!r) return;
        setUI.mem[r.key] = r.content;
        delete setUI.drafts[r.key];
        closeSheet();
        toast("已退回到这一版");
        if (currentPage === "settings" && setUI.view) renderSettings();
      } }, "退回到这一版"))));
}

// ===== 页面里的下一层 =====
// 设置的子页、资料详情、新建资料……顶栏左上角变成 ‹、标题换成这一层的名字；系统返回键和 ‹ 都退回上一层。
// 每个页面自己报告“现在是不是在下一层”：{ title, back, action }，back 返回 false 表示没退成（比如选了“继续编辑”）
function subLevel() {
  if (currentPage === "history" && !$("#day-view").classList.contains("hidden")) {
    // 从复习卡「去原对话」过来的：返回回到复习的那张卡
    if (state.dayFromReview) return { title: state.dayTitle || PAGES.history.title, back: () => { state.dayFromReview = false; showPage("grouped-review"); } };
    return { title: state.dayTitle || PAGES.history.title, back: loadHistory };
  }
  if (currentPage === "pronunciation") return PAGES.pronunciation?.subLevel();
  if (currentPage === "listen") return PAGES.listen?.subLevel();
  if (currentPage === "settings" && setUI.view) return { title: SETTINGS_VIEWS[setUI.view], back: settingsBack, confirm: (MEM_FIELDS[setUI.view] || []).some(k => k in setUI.drafts) ? confirmSettingsBack : null, action: settingsTopAction() };
  if (currentPage === "materials" && typeof materialSubLevel === "function") return materialSubLevel();
  return null;
}
// Android owns the edge gesture and calls irisBack(). A subpage only animates
// after navigation is committed, using the already styled, live header and page.
let parentScroll = 0, returnPending = false;
let subAnimations = [];
function stopSubAnimations() {
  for (const animation of subAnimations) animation.cancel();
  subAnimations = [];
  $("#main").classList.remove("sub-transition");
}
// 跨页面打开的下一层（例如对话里点资料标签打开资料详情）：记下从哪来，返回时回到那里
function captureOrigin() {
  const o = { page: currentPage, y: window.scrollY };
  if (currentPage === "gaps") o.filter = gapBranchFilter;
  if (currentPage === "history" && !$("#day-view").classList.contains("hidden") && state.dayConv) o.day = { conv: state.dayConv, msg: state.dayMsg };
  return o;
}
function returnToOrigin(o) {
  if (o.page === "gaps") gapBranchFilter = o.filter || null;
  if (o.page === "chat") chatReturnY = o.y || null;
  if (o.day) openDay(o.day.conv, o.day.msg);
  else showPage(o.page);
  if (o.page === "home" || o.page === "chat" || !o.y) return;
  // 页面内容是异步加载的：等内容高度够了再滚回原来的位置（最多等 2 秒）
  const epoch = navigationEpoch, t0 = performance.now();
  const tick = () => {
    if (epoch !== navigationEpoch) return;
    const max = document.scrollingElement.scrollHeight - innerHeight;
    if (max >= o.y - 2 || performance.now() - t0 > 2000) {
      window.scrollTo({ top: Math.min(o.y, max), behavior: "instant" });
      return;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(() => requestAnimationFrame(tick));
}
function resetSubNavigation() {
  stopSubAnimations();
  parentScroll = 0;
  returnPending = false;
}
function rememberParentScroll() {
  parentScroll = window.scrollY;
}
function presentSubpage(back = false) {
  stopSubAnimations();
  window.scrollTo({top: back ? parentScroll : 0, behavior: "instant"});
  if (isWide() || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const main = $("#main");
  main.classList.add("sub-transition");
  const frames = [
    {transform: "translateX(" + (back ? -10 : 14) + "px)", opacity: 0.9},
    {transform: "translateX(0)", opacity: 1},
  ];
  const timing = {duration: back ? 150 : 180, easing: "cubic-bezier(.2,.7,.25,1)"};
  const animations = [$("#topbar"), document.getElementById("page-" + currentPage)]
    .map(el => el.animate(frames, timing));
  subAnimations = animations;
  Promise.allSettled(animations.map(animation => animation.finished)).then(() => {
    if (subAnimations === animations) stopSubAnimations();
  });
}
async function returnFromSubpage() {
  const sub = subLevel();
  if (!sub || returnPending) return;
  const epoch = navigationEpoch;
  returnPending = true;
  try {
    if (sub.confirm && !await sub.confirm()) return;
    if (epoch !== navigationEpoch) return;
    await sub.back();
    if (epoch === navigationEpoch) {
      presentSubpage(true);
      parentScroll = 0;
    }
  } finally {
    if (epoch === navigationEpoch) returnPending = false;
  }
}

// ---------- 启动 ----------

// 更新说明：每次给所有人发版加一条，最新的放最前面。
// 只弹最新一条；还没对话过的新用户不弹（看首次介绍），直接记为已读。设置 →「更新记录」能回看全部。
const RELEASES = [
  { id: "2026-11-30", date: "11 月 30 日", items: [
    ["新增「资料」", "菜单 → 资料，上传 PDF、Word、txt、字幕、音频或视频，转成文字后按日期列出。扫描版 PDF 也能识别；太长的会按顺序分成几份。"],
    ["在对话里 @ 资料", "打字时输入 @，或点 ＋ →「@ 资料」，选一份再提问。打字和通话都能用，Iris 按资料的内容回答。"],
    ["上传前确认，途中能取消", "选好文件先确认一次；上传中、处理中都能点「取消」。"],
    ["返回回到原处", "在对话里点资料标签打开资料，返回就回到对话刚才的位置。"],
  ] },
  { id: "2026-11-29", date: "11 月 29 日", items: [
    ["打字和通话是同一段对话", "通话中也能打字、发截图，Iris 用声音接着回答；挂断后再打字，她也记得电话里聊过什么。"],
    ["右上角就是电话", "点它接通，再点挂断。离开首页通话不会断，只有挂断才结束。"],
    ["返回和菜单分开了", "贴着屏幕边缘右划是返回，稍靠里右划打开菜单。"],
    ["复习的队列移到上面", "一张卡一根细条，颜色是类别，空一格是换了一天；点一下或按住拖，跳到那张。"],
    ["＋ 里的视频链接和文件先下线了", "正在重做。"],
  ] },
  { id: "2026-11-23", date: "11 月 23 日", items: [
    ["GAP 全部重新整理", "按一段段对话找出你真正卡住的点，卡片更短更准，每张都归到六大类下面的具体小类。"],
    ["新增「图谱」", "在菜单「GAP 库」下面。所有卡画成一张图，颜色是类别；右上角能切到土星近景。"],
    ["复习改版", "整屏只有问题，点一下看答案；想起来了往左划，没想起来点「还不熟」。记得的卡间隔越拉越长，之后毕业。"],
    ["GAP 库", "先按六大类折叠，用日历和类型筛选。"],
  ] },
];
const releaseKey = () => `saturn-release-seen:${state.status?.account_id || "local"}`;
let releaseCheck = null, lastHangupAt = 0;
function releaseIdle() {
  const b = document.body.classList;
  return currentPage === "home" && !document.hidden && !state.awake && !hf.on && !hf.connecting && !state.sending
    && !hc.take && !hc.messageRefs.length && !hc.callRefs.length && !edgeRequest
    && !b.contains("composing") && !b.contains("drawer-open") && !$("#hc-input").value.trim()
    && !document.querySelector(".dialog-overlay, .gl-pop, .pr-overlay")
    && Date.now() - lastHangupAt > 30000; // 刚挂断不弹，留到下次自然回到首页
}
// 启动、回到首页、从后台切回来时都检查一次；当时不空闲就等下一次
function maybeShowRelease() {
  if (PREVIEW_NEW_DAY || releaseCheck || !state.status) return;
  const latest = RELEASES[0];
  let seen;
  try { seen = localStorage.getItem(releaseKey()); } catch { return; }
  if (seen === latest.id) return;
  const markSeen = () => { try { localStorage.setItem(releaseKey(), latest.id); } catch {} };
  releaseCheck = (async () => {
    if (!seen) { // 这台设备上没有记录：还没对话过就是新用户
      const days = await api("/api/days").catch(() => null);
      if (!days) return;
      if (!days.length) return markSeen();
    }
    const edgePending = await irisPlugin()?.edgePending?.().catch(() => null);
    if (edgePending?.pending || !releaseIdle()) return;
    markSeen();
    showReleaseSheet([latest], "这次更新");
  })().finally(() => { releaseCheck = null; });
}
// 从底部滑上来的一张卡：几条更新、一个「知道了」。点外面、按返回也是关
function showReleaseSheet(releases, title) {
  document.querySelector(".update-sheet")?.remove();
  const one = releases.length === 1;
  const close = () => {
    if (overlay.classList.contains("leaving")) return;
    document.removeEventListener("keydown", onKey);
    overlay.classList.add("leaving");
    setTimeout(() => overlay.remove(), 240);
  };
  const onKey = (e) => e.key === "Escape" && close();
  const items = (r) => r.items.map(([t, s]) => h("div", { class: "us-item" }, h("b", {}, t), s && h("p", {}, s)));
  const overlay = h("div", { class: "dialog-overlay update-sheet", onclick: (e) => e.target === overlay && close() },
    h("div", { class: "us-card", role: "dialog", "aria-modal": "true", "aria-label": title },
      h("div", { class: "us-grip", "aria-hidden": "true" }),
      h("div", { class: "us-head" }, h("h2", {}, title), one && h("span", { class: "us-date" }, releases[0].date)),
      h("div", { class: "us-body" }, ...(one ? items(releases[0]) : releases.map((r) =>
        h("section", { class: "us-release" }, h("h3", { class: "us-date" }, r.date), ...items(r))))),
      h("button", { type: "button", class: "primary us-ok", onclick: close }, "知道了")));
  document.addEventListener("keydown", onKey);
  document.body.append(overlay);
}

// 通话中去了别的页面：顶栏显示“通话中 计时”，点一下回到通话
function topCallBadge() {
  const el = $("#top-call");
  const on = !!state.awake && currentPage !== "home";
  el.hidden = !on;
  if (!on) return;
  const sec = dockGlow.since ? Math.floor((Date.now() - dockGlow.since) / 1000) : 0;
  el.textContent = `${hf.userMuted ? "已静音" : "通话中"}${dockGlow.since ? ` ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}` : ""}`;
}
setInterval(topCallBadge, 1000);
$("#top-call").addEventListener("click", () => { haptic("tick"); showPage("home"); });

(async function init() {
  state.status = await api("/api/status");
  $("#mock-banner").classList.toggle("hidden", !state.status.mock);
  try { state.captions = localStorage.getItem("captions") !== "0"; } catch {}
  Iris.mount($("#iris-stage"));
  Iris.setStyle(irisStyle());
  applyTheme();
  applyInsets();
  Iris.onRecallTap(recallAsk);
  await listenToBubble();
  await loadToday().catch((err) => toast(err.message, 5000));
  showPage("home");
  firstRunIntro();
  listenToShare(); // 从别的应用分享截图、链接进来（安卓 App）
  listenToEdge();
})();
