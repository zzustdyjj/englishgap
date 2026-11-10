// 模板与导出：选模板 → 预览 → 导出；模板可以导入（给样例让 AI 生成）、用一句话让 AI 改、自己调整、退回历史版本。
// 依赖 app.js 里的 h / $ / api / jsonBody / toast。

const tpl = { list: [], options: null, current: null, draft: null };

const TEXT_FIELDS = () => tpl.options.fields.filter((f) => f.kind === "text" && f.id !== "ai");
const fieldName = (id) => tpl.options.fields.find((f) => f.id === id)?.name || id;

async function loadExportTab(selectId) {
  const capabilities = await api('/api/status');
  for (const format of ['docx', 'print']) document.querySelector(`[data-export="${format}"]`).hidden = !capabilities.tutor_features?.exports;
  if (!tpl.options) tpl.options = await api("/api/templates/options");
  tpl.list = await api("/api/templates");
  renderTemplateSelect(selectId);
  refreshPreview();
}

function renderTemplateSelect(selectId) {
  const sel = $("#tpl-select");
  let saved = null;
  try { saved = localStorage.getItem("exportTemplate"); } catch {}
  const want = selectId ?? (sel.value || saved);
  const mine = tpl.list.filter((t) => !t.builtin);
  const builtin = tpl.list.filter((t) => t.builtin);
  const opt = (t) => h("option", { value: t.id }, t.name);
  sel.replaceChildren(
    mine.length ? h("optgroup", { label: "我的模板" }, ...mine.map(opt)) : null,
    h("optgroup", { label: "内置模板（参考，可复制后修改）" }, ...builtin.map(opt)),
  );
  sel.value = tpl.list.some((t) => t.id === want) ? want : (mine[0] || builtin[0]).id;
  tpl.current = tpl.list.find((t) => t.id === sel.value);
}

$("#tpl-select").addEventListener("change", () => {
  tpl.current = tpl.list.find((t) => t.id === $("#tpl-select").value);
  try { localStorage.setItem("exportTemplate", tpl.current.id); } catch {}
  closeTemplatePanel();
  refreshPreview();
});

// ---------- 筛选与预览 ----------

function exportParams(extra = {}) {
  const params = new URLSearchParams({ template: tpl.current.id });
  for (const [k, v] of new FormData($("#export-filters"))) if (v) params.set(k, v);
  for (const [k, v] of Object.entries(extra)) params.set(k, v);
  return params;
}

function describeFilters() {
  const f = Object.fromEntries(new FormData($("#export-filters")));
  const parts = [];
  if (f.start || f.end) parts.push(`${f.start || "最早"} 至 ${f.end || "今天"}`);
  if (f.category) parts.push(f.category);
  parts.push({ "": "全部状态", active: "学习中", observing: "观察中", solved: "已解决" }[f.status || ""]);
  return parts.join(" · ");
}

let previewSeq = 0;
async function refreshPreview() {
  if (!tpl.current) return;
  $("#filters-summary").textContent = `筛选：${describeFilters()}`;
  const seq = ++previewSeq;
  const hasAI = tpl.current.spec.blocks.some((b) => b.source === "ai");
  $("#preview-info").textContent = hasAI ? "生成预览中…（模板里有 AI 补全，第一次会慢一些）" : "生成预览中…";
  try {
    const res = await api(`/api/export/preview?${exportParams()}`);
    if (seq !== previewSeq) return;
    $("#preview").innerHTML = res.html || "";
    $("#preview-info").textContent = res.total
      ? `预览前 ${res.shown} 条，共 ${res.total} 条${res.warnings.length ? " · " + res.warnings.join("；") : ""}`
      : "没有符合筛选条件的 GAP。";
  } catch (err) {
    if (seq === previewSeq) $("#preview-info").textContent = err.message;
  }
}
$("#export-filters").addEventListener("change", refreshPreview);

// ---------- 导出 ----------

function htmlToText(html) {
  const div = document.createElement("div");
  div.innerHTML = html;
  return div.innerText;
}

async function copyExport() {
  const url = `/api/export?${exportParams({ format: "fragment" })}`;
  toast("正在准备内容…");
  try {
    if (!window.ClipboardItem || !navigator.clipboard?.write) throw new Error("no clipboard api");
    const html = fetch(url).then((r) => {
      if (!r.ok) throw new Error(`请求失败（${r.status}）`);
      return r.text();
    });
    await navigator.clipboard.write([new ClipboardItem({
      "text/html": html.then((t) => new Blob([t], { type: "text/html" })),
      "text/plain": html.then((t) => new Blob([htmlToText(t)], { type: "text/plain" })),
    })]);
  } catch {
    // 不支持新剪贴板接口时：放进一个看不见的区域，选中后复制
    const res = await fetch(url);
    const box = h("div", { style: "position:fixed;left:-9999px;top:0" });
    box.innerHTML = await res.text();
    document.body.append(box);
    const range = document.createRange();
    range.selectNodeContents(box);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    const ok = document.execCommand("copy");
    getSelection().removeAllRanges();
    box.remove();
    if (!ok) return toast("复制失败，可以先导出网页，再全选复制", 5000);
  }
  toast("已复制，可以直接粘贴到 OneNote 或 Word", 4000);
}

document.querySelectorAll("[data-export]").forEach((btn) => btn.addEventListener("click", () => {
  const format = btn.dataset.export;
  if (format === "copy") return copyExport();
  const url = `/api/export?${exportParams({ format })}`;
  if (format === "html" || format === "pdf" || format === "print") window.open(url, "_blank");
  else location.href = url; // Markdown 压缩包、Excel 直接下载
}));

// ---------- 修改模板 ----------

function closeTemplatePanel() {
  $("#tpl-panel").replaceChildren();
}

async function ensureOwnTemplate() {
  if (!tpl.current.builtin) return true;
  if (!confirm(`内置模板只作参考，不能直接改。\n复制一份「${tpl.current.name}」到“我的模板”再改？`)) return false;
  const t = await api("/api/templates", jsonBody("POST", { source: tpl.current.id }));
  await loadExportTab(t.id);
  return true;
}

$("#tpl-edit-btn").addEventListener("click", async () => {
  if ($("#tpl-panel .tpl-editor")) return closeTemplatePanel();
  if (!(await ensureOwnTemplate())) return;
  openEditor();
});

function openEditor(message) {
  tpl.draft = structuredClone(tpl.current.spec);
  tpl.draftName = tpl.current.name;
  const panel = h("div", { class: "card tpl-editor" });
  $("#tpl-panel").replaceChildren(panel);
  renderEditor(panel, message);
}

function renderEditor(panel, message) {
  const t = tpl.current;
  const instruction = h("textarea", { class: "answer-input", rows: "2", placeholder: "例如：情景那部分我不需要；加上音标和一个例句；把意思放到最前面；按日期分组" });
  const reviseBtn = h("button", { class: "primary", onclick: () => reviseTemplate(instruction, reviseBtn) }, "让 AI 改");
  const history = h("details", { class: "tpl-history", ontoggle: (e) => e.target.open && loadVersions(history) },
    h("summary", {}, `历史版本（${t.versions} 版）`), h("div", { class: "muted" }, "加载中…"));
  panel.replaceChildren(...[
    message && h("div", { class: "notice" }, message),
    h("div", { class: "label" }, "说一句话让 AI 改"),
    instruction,
    h("div", { class: "actions" }, reviseBtn),
    h("hr"),
    h("div", { class: "label" }, "自己调整"),
    renderDraftSettings(),
    h("div", { class: "tpl-blocks" }, ...tpl.draft.blocks.map((b, i) => renderDraftBlock(panel, b, i))),
    h("div", { class: "actions" },
      h("button", { onclick: () => { tpl.draft.blocks.push({ label: fieldName("answer"), source: "answer", style: "line", show_label: true, _auto: true }); renderEditor(panel); } }, "＋ 添加一块"),
      h("button", { class: "primary", onclick: saveDraft }, "保存调整"),
      h("button", { onclick: closeTemplatePanel }, "收起")),
    h("hr"),
    history,
    h("div", { class: "actions" }, h("button", { class: "btn-bad", onclick: deleteTemplate }, "删除这个模板")),
  ].filter(Boolean));
}

function selectEl(options, value, onchange) {
  const el = h("select", { onchange: (e) => onchange(e.target.value) },
    ...Object.entries(options).map(([k, v]) => h("option", { value: k, selected: k === value ? "" : null }, v)));
  return el;
}

function renderDraftSettings() {
  const d = tpl.draft;
  const name = h("input", { value: tpl.draftName, oninput: (e) => (tpl.draftName = e.target.value) });
  const title = h("input", { value: d.title, oninput: (e) => (d.title = e.target.value) });
  const itemTitle = selectEl(Object.fromEntries(TEXT_FIELDS().map((f) => [f.id, f.name])), d.item_title[0], (v) => (d.item_title = [v]));
  return h("div", { class: "tpl-settings" },
    h("label", {}, "模板名称", name),
    h("label", {}, "文档标题", title),
    h("label", {}, "每条的标题", itemTitle),
    h("label", {}, "分组", selectEl(tpl.options.groups, d.group_by, (v) => (d.group_by = v))),
    h("label", {}, "排序", selectEl(tpl.options.sorts, d.sort, (v) => (d.sort = v))));
}

function renderDraftBlock(panel, b, i) {
  const blocks = tpl.draft.blocks;
  const move = (delta) => {
    const j = i + delta;
    if (j < 0 || j >= blocks.length) return;
    [blocks[i], blocks[j]] = [blocks[j], blocks[i]];
    renderEditor(panel);
  };
  const sources = Object.fromEntries(tpl.options.fields.map((f) => [f.id, f.name]));
  const kind = tpl.options.fields.find((f) => f.id === b.source)?.kind;
  return h("div", { class: "tpl-block" },
    h("div", { class: "tpl-block-row" },
      h("span", { class: "tpl-index" }, String(i + 1)),
      h("input", { value: b.label, title: "这一块的名称", oninput: (e) => { b.label = e.target.value; b._auto = false; } }),
      selectEl(sources, b.source, (v) => {
        b.source = v;
        if (v === "ai" && !b.prompt && !b._auto) b.prompt = b.label;
        if (b._auto) b.label = v === "ai" ? (b.prompt || "AI 补充") : fieldName(v); // 新加的块：名称跟着内容走，直到用户自己改名
        renderEditor(panel);
      }),
      kind === "image" || kind === "audio" ? null : selectEl(tpl.options.styles, b.style, (v) => (b.style = v)),
      h("label", { class: "check", title: "显示这一块的名称" },
        h("input", { type: "checkbox", checked: b.show_label ? "" : null, onchange: (e) => (b.show_label = e.target.checked) }), "显示名称"),
      h("button", { class: "ghost", title: "上移", onclick: () => move(-1) }, "↑"),
      h("button", { class: "ghost", title: "下移", onclick: () => move(1) }, "↓"),
      h("button", { class: "ghost btn-bad", title: "删除", onclick: () => { blocks.splice(i, 1); renderEditor(panel); } }, "✕")),
    b.source === "ai" && h("input", {
      class: "tpl-prompt", value: b.prompt || "", placeholder: "让 AI 补充什么？例如：美式音标；词性；一个简单的英文例句",
      oninput: (e) => {
        b.prompt = e.target.value;
        if (b._auto) {
          b.label = b.prompt.slice(0, 20) || "AI 补充";
          e.target.closest(".tpl-block").querySelector("input:not([type])").value = b.label;
        }
      },
    }));
}

async function saveDraft() {
  try {
    const t = await api(`/api/templates/${tpl.current.id}`, jsonBody("PUT", { name: tpl.draftName, spec: tpl.draft }));
    await loadExportTab(t.id);
    openEditor("已保存，下面的预览已更新");
  } catch (err) {
    toast(err.message, 4000);
  }
}

async function reviseTemplate(instruction, btn) {
  const text = instruction.value.trim();
  if (!text) return toast("说说想怎么改");
  btn.disabled = true;
  btn.textContent = "AI 修改中…";
  try {
    const res = await api(`/api/templates/${tpl.current.id}/revise`, jsonBody("POST", { instruction: text }));
    await loadExportTab(res.template.id);
    openEditor(res.changed ? `✅ ${res.summary}` : `模板没有变化：${res.summary}`);
    if (res.changed) addUndo();
  } catch (err) {
    toast(err.message, 5000);
    btn.disabled = false;
    btn.textContent = "让 AI 改";
  }
}

// AI 改完后可以一键撤销：退回到上一版
function addUndo() {
  const notice = $("#tpl-panel .notice");
  notice?.append(h("button", {
    onclick: async () => {
      const versions = await api(`/api/templates/${tpl.current.id}/versions`);
      if (versions.length < 2) return;
      await api(`/api/templates/${tpl.current.id}/versions/${versions[1].id}/restore`, { method: "POST" });
      await loadExportTab(tpl.current.id);
      openEditor("已撤销这次修改");
    },
  }, "撤销"));
}

async function loadVersions(box) {
  const versions = await api(`/api/templates/${tpl.current.id}/versions`);
  box.replaceChildren(box.querySelector("summary"), ...versions.map((v) => h("div", { class: "tpl-version" },
    h("span", { class: "muted" }, fmtDate(v.created_at)),
    h("span", {}, v.note),
    v.current ? h("span", { class: "tag" }, "当前") : h("button", {
      onclick: async () => {
        await api(`/api/templates/${tpl.current.id}/versions/${v.id}/restore`, { method: "POST" });
        await loadExportTab(tpl.current.id);
        openEditor("已退回到这个版本");
      },
    }, "退回到这版"))));
}

async function deleteTemplate() {
  if (!confirm(`删除模板「${tpl.current.name}」？历史版本会一起删除。`)) return;
  await api(`/api/templates/${tpl.current.id}`, { method: "DELETE" });
  closeTemplatePanel();
  await loadExportTab("");
  toast("已删除");
}

// ---------- 导入新模板 ----------

$("#tpl-import-btn").addEventListener("click", () => {
  if ($("#tpl-panel .tpl-import")) return closeTemplatePanel();
  let image = null;
  const name = h("input", { placeholder: "模板名称（可不填，AI 会起名）" });
  const text = h("textarea", {
    class: "answer-input", rows: "5",
    placeholder: "粘贴一页你自己的笔记（文字），或描述想要的格式。\n例如：单词、音标、中文意思、一个例句，按日期分组。\n也可以直接 Ctrl+V 粘贴笔记截图。",
  });
  const preview = h("img", { class: "tpl-sample hidden", alt: "样例截图" });
  const setImage = (file) => {
    image = file;
    preview.src = URL.createObjectURL(file);
    preview.classList.remove("hidden");
  };
  const fileInput = h("input", { type: "file", accept: "image/*", hidden: "", onchange: (e) => e.target.files[0] && setImage(e.target.files[0]) });
  text.addEventListener("paste", (e) => {
    const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
    if (file) { e.preventDefault(); setImage(file); }
  });
  const go = h("button", { class: "primary" }, "让 AI 生成模板");
  go.addEventListener("click", async () => {
    if (!text.value.trim() && !image) return toast("粘贴一份笔记样例，或选一张截图");
    const form = new FormData();
    form.append("text", text.value);
    form.append("name", name.value);
    if (image) form.append("image", await shrinkImage(image));
    go.disabled = true;
    go.textContent = "AI 正在看你的样例…";
    try {
      const res = await api("/api/templates/import", { method: "POST", body: form });
      await loadExportTab(res.template.id);
      openEditor(`✅ 已生成「${res.template.name}」。${res.notes}\n不满意可以直接在下面说怎么改。`);
    } catch (err) {
      toast(err.message, 5000);
      go.disabled = false;
      go.textContent = "让 AI 生成模板";
    }
  });
  $("#tpl-panel").replaceChildren(h("div", { class: "card tpl-import" },
    h("div", {}, "给一份你自己的笔记样例，AI 会照着它的结构设计模板（有哪些部分、什么顺序、叫什么）。分栏、颜色这类版式还原不了。"),
    name, text,
    h("div", { class: "actions" },
      h("label", { class: "btn-like" }, "🖼 选择笔记截图", fileInput),
      go,
      h("button", { onclick: closeTemplatePanel }, "取消")),
    preview));
});
