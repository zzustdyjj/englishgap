# F 个性化材料与资料定制教学执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 把已有GAP、资料和对话证据用于用户主动开启的短练习与自由教学。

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

A/C/D；发音分析步骤依赖E2；不依赖图谱已全部完成。

## Task F1：能力观察和按请求生成材料

**Files:** 新增 app/tutor/learner.py、app/tutor/material_generation.py、tests/test_tutor_materials.py；修改 app/tutor/models.py、app/memory.py、app/materials.py、static/materials.js。

**Interfaces:** summarize_ability(db, since)->AbilityObservation(dimensions,evidence_ids,uncertainty)；generate_material(db, request:MaterialRequest)->GeneratedMaterial；request含goal、source_material_ids、gap_ids、interest、effective_preferences；产物含text、source_refs、adaptation_notes、gap_targets。

- [ ] **Step 1 — 行为测试/基线：** test_no_fabricated_cefr_or_vocabulary_count；test_source_facts_preserved；test_original_not_overwritten；test_gap_selection_is_owned_and_active；test_generation_only_on_request_or_explicit_opt_in；test_uncertain_claim_marked；test_once_easy_does_not_promote_level。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 能力观察保留证据/时间不充当精确诊断；不能自动覆盖C的明确偏好。生成兴趣短文/听说素材时保留原材料与新版本，目标GAP数量按请求/可读性控制，不硬塞所有未掌握词。用户明确允许每日生成才建立该偏好，否则不自动推送。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_materials.py -q；人工对照三种难度、专业资料与同主题GAP的事实和语言质量。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: generate requested learning materials from learner evidence`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task F2：可调整教学大纲与主动 Role-play

**Files:** 新增 app/tutor/lessons.py、tests/test_tutor_lessons.py、scripts/ui_checks/tutor_lessons.py；修改 app/tutor/models.py、app/tutor/planner.py、static/app.js（尽量只接线）。

**Interfaces:** create_lesson(db, goal, material_ids, gap_ids, mode:guided|roleplay, ctx)->LessonPlan；advance_lesson(db, lesson_id, event:LessonEvent)->LessonState；LessonEvent含request_id、kind:answer|skip|explain|switch|finish；每步目标/依赖/提示程度与D动作分开。

- [ ] **Step 1 — 行为测试/基线：** test_real_life_sharing_never_enters_roleplay；test_explicit_roleplay_uses_source_material；test_skip_and_question_do_not_force_script；test_repeat_not_enable_scoring；test_answer_after_hint_not_independent_pass；test_interrupt_wait_can_resume_or_finish；test_drill_answer_not_leaked。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 默认生成短大纲并可修改，概念引入/示范/跟读/变式不是每题必走流程。基于资料真实内容自由交流；复用D等待执行器，复用A事件记录，复用C范围偏好。结束教学回到日常上下文；不新增必须填写的一长串表单。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_lessons.py -q；本地mock运行python scripts/ui_checks/tutor_lessons.py；用自建实验室介绍材料演示打断、追问、跳过和变式检验。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: support opt-in material-guided lessons and roleplay`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
