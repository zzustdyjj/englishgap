# B GAP 多格式导出执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 先交付一个可独立使用的功能：一致的个人笔记可编辑、可筛选、可打印。

**Architecture:** 复用现有应用，通过增量模块、结构化数据与程序校验实现；遵守总计划所有约束。

**Tech Stack:** 现有 Python/FastAPI/SQLite、原生 JS、实时语音与 TTS；新依赖先验证。

**Spec:** [总计划](../2026-11-10-omni-v2-master.md)；[融合需求](../../specs/项目申报内容_需求融合版_2026-11-10.md)。

## Global Constraints

- 总计划 Global Constraints 全部适用，用户审核前不执行实现步骤。
- 文件路径均相对大版本工作树；新模块/测试/类型为拟新增，不代表已经存在。
- 模型产生的语义判断须与程序执行分开验证，新增API必须保持账户隔离。
- 所有测试先用临时数据，不下载生产数据库；相关修改本地提交，不默认推送或部署。

## Review Focus

对应总计划五类风险；本类在各任务测试中给出具体断言。程序测试与真实模型/设备验收分别记录。

## 前置依赖

0；不依赖图谱。G阶段再追加关联信息。

## Task B1：统一导出快照并生成 Word

**Files:** 新增 app/exports.py、tests/test_exports.py；修改 app/main.py 导出路由、app/templating.py、app/notes_xlsx.py、static/templates.js。

**Interfaces:** build_export_snapshot(db, filters:ExportFilters)->ExportSnapshot；ExportFilters沿用日期/类别/状态/模板筛选；Snapshot含schema_version、generated_at、entries(原句/场景/解释/状态/可选音频引用)，render_docx(snapshot)->bytes。新增format=docx，保留现有format行为。

- [ ] **Step 1 — 行为测试/基线：** test_same_filters_same_entries_across_formats；test_docx_editable_text_and_chinese；test_export_cross_account_denied；test_deleted_or_ignored_not_exported；test_empty_export_readable；test_untrusted_text_is_plain_content。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 复用现有python-docx依赖生成真正可编辑段落/表格；避免用整页图片冒充Word。原有Excel列结构尽量保留。音频引用不嵌入登录凭据或永久公开令牌，离线无音频时说明。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_exports.py -q；解包docx核查word/document.xml并在文档预览中检查长句、中文、分页。需生成Word时按documents技能渲染检查。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: export editable GAP notes from a shared snapshot`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task B2：直接 PDF 与打印排版

**Files:** 修改 app/exports.py、app/main.py、static/templates.js、requirements.txt（仅验证后添加）；新增 tests/test_pdf_exports.py、scripts/ui_checks/exports_flow.py。

**Interfaces:** render_pdf(snapshot:ExportSnapshot)->bytes；format=pdf返回application/pdf与.pdf文件名；原打印网页能力移为明确print选项或保留网页打印按钮，旧入口兼容说明。

- [ ] **Step 1 — 行为测试/基线：** test_pdf_signature_and_extractable_chinese；test_long_notes_page_break；test_pdf_matches_snapshot；test_failed_render_returns_visible_error_without_leaking_paths；test_export_does_not_modify_learning_data。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 在隔离环境验证服务端PDF引擎及可合法分发的中文字体；优先评估ReportLab完成简单稳定版式，写下字体/依赖检查结果再锁定。使用同一快照渲染三格式，不让模型分别生成内容。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_exports.py tests/test_pdf_exports.py -q；本地mock运行python scripts/ui_checks/exports_flow.py；按pdf技能渲染并检查A4打印。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: deliver printable PDF GAP notes`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
