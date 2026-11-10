# G GAP 关联星图与关联教学执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 先保证关系正确可追溯，再提供可读展示与按需关联练习。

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

A学习证据；展示不改现有土星默认形态；与B/F通过稳定接口衔接。

## Task G1：候选关系与带证据的关联存储

**Files:** 新增 app/gap_graph.py、tests/test_gap_graph.py、tests/fixtures/gap_graph_cases.json；修改 app/models.py、app/db.py、app/organize.py。

**Interfaces:** propose_relations(db, gap_id:int)->list[RelationCandidate]；confirm_relation(db,candidate_id,status:confirmed|rejected)->GapRelation；GapRelation(source_gap_id,target_gap_id,type:same_rule|confusable|prerequisite|possible_transfer, evidence_refs, rationale, confidence,status,version)。prerequisite有方向，其余规范排序去重。

- [ ] **Step 1 — 行为测试/基线：** test_similarity_not_duplicate_merge；test_same_rule_not_identical_meaning；test_prerequisite_direction_and_cycle_review；test_transfer_is_hypothesis_not_fact；test_cross_tenant_edge_rejected；test_rejected_relation_not_recreated_without_new_evidence；test_repeated_organize_idempotent。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 保留Unit/Gap/Encounter模型，不用图谱替换判重。先固定规则/共享语法标签检索候选，再模型判断关系，记录证据；语义检索规模不足时不引入向量数据库。关系确认与节点合并分开；可能中式迁移保留假设标签。自动确认仅用于可验证共享规则，其余候选可查看修正。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_gap_graph.py -q；在自建标注集分别统计误连接/漏连接/错合并（应为0）/方向错误，不以边数多作为质量目标。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: add evidenced GAP relationships without merging knowledge nodes`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task G2：星图展示、关联练习与导出扩展

**Files:** 新增 app/api/gap_graph.py、static/gap-graph.js、tests/test_gap_graph_api.py、scripts/ui_checks/gap_graph.py；修改 static/app.js、static/index.html、app/exports.py、app/tutor/lessons.py。

**Interfaces:** GET /api/gaps/{gap_id}/relations 返回节点、关系、依据与status；POST /api/gap-relations/{id}/decision；get_related_targets(db,gap_id,goal,limit:int=3)->list[GapTarget]。默认展示已确认关系，候选需明确标签；按已授权上下文隔离。

- [ ] **Step 1 — 行为测试/基线：** test_graph_view_keeps_existing_saturn_views；test_large_graph_neighborhood_is_bounded；test_relation_reason_visible_and_reversible；test_related_not_auto_reviewed_together；test_export_related_sections_same_snapshot；test_deleted_or_ignored_nodes_handled；test_disabled_graph_old_library_works。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 从GAP详情进入邻域视图，默认最多50节点/100边并可展开，不把全库线条一股脑叠到土星；用户要求‘这一类一起练’才交F，按先后依赖安排，易混关系采用有区分的练习。B导出可选带关系依据，不改变原有默认笔记内容。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_gap_graph.py tests/test_gap_graph_api.py tests/test_exports.py -q；本地mock运行python scripts/ui_checks/gap_graph.py；造小库/大库测可读性、分页、回退和浅色主题。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: explore and practice related GAPs with explainable graph views`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
