# 0 基线、兼容与公共约定执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 在不改线上行为的前提下明确代码基线、建立新增能力的隔离与撤回入口。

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

用户审核总计划后开始。

## Task 0.1：核对分叉并建立兼容台账

**Files:** 新增 docs/omni-v2/基线差异与兼容清单.md；检查 app/main.py、app/voice.py、app/schedule.py、static/app.js、static/account-transport.js 与 main 中 app/api、app/uploads.py、static/core/transport.js；测试 tests/test_realtime_voice.py、tests/accounts_check.py。

**Interfaces:** 本任务不新增业务接口。产物逐项列出：仅 main 存在 / 仅语音基线存在 / 等价但提交不同 / 后续确实需要移植的修复。

- [ ] **Step 1 — 行为测试/基线：** 先复核现有基线；每个选中的修复必须引用现有失败复现或新增行为测试。不能仅凭文件不同就认定遗漏。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 保留 ecfe058 起点的线上行为；默认不合并 main。若某个修复确需提前移植，作为单独提交，并检查 OpenAPI、鉴权及安卓插件兼容；无实际缺陷则只完成台账。
- [ ] **Step 4 — 验证：** python -m pytest -q；python tests/accounts_check.py；node tests/live_voice.cjs；node tests/voice_bargein.cjs；node tests/edge_voice.cjs。期望全部退出 0；不把旧 157 数字当作后续固定测试数。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `docs: audit v2 baseline and compatibility`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task 0.2：新增能力开关与公共请求上下文

**Files:** 新增 app/tutor/__init__.py、app/tutor/contracts.py、app/tutor/features.py、app/tutor/models.py；修改 app/db.py 的初始化注册；新增 tests/test_tutor_contracts.py。

**Interfaces:** RequestContext(turn_id:str, user_text:str, source_message_id:int|None, conversation_id:int, call_id:str|None, device_id:str, study_id:str|None, now:datetime, timezone:str)；feature_enabled(db, name:str)->bool。TutorFeature(name主键, enabled默认False)存于现有每账户数据库；不接受前端任意账户ID。功能名 teaching_policy/exports/preferences/audio_control/voice_evidence/learning/graph。

- [ ] **Step 1 — 行为测试/基线：** test_flags_default_off：旧账户新增表后全部关闭、旧数据不变；test_tenant_features_isolated：两个账户同名开关互不影响；test_context_rejects_invalid_scope：缺少必要标识的通话作用域不被接受。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 沿用现有 Base 和增量初始化；把新表注册接入实际初始化路径。context只由已鉴权入口生成；子功能关闭时不影响旧API。先用开发脚本或测试开启，不新增复杂用户设置页。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_contracts.py -q；python tests/accounts_check.py。期望通过，开关关闭时旧接口契约不变。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: isolate tutor v2 capabilities by account`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
