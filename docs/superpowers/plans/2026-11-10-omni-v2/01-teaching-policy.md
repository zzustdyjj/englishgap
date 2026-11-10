# A 教学边界与弹性纠错执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 先纠正默认教学行为，并让新增教学请求能保留来源与意图证据。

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

0；精细动作在 D 执行，本类先提供统一策略接口。

## Task A1：统一教学策略和复习门控

**Files:** 新增 app/tutor/policy.py、tests/test_teaching_policy.py、tests/fixtures/tutor_requests.json；修改 app/prompts.py、app/agent_default.md、app/weave.py、app/main.py、app/realtime_voice.py。

**Interfaces:** TurnIntent(mode: casual|question|audio_control|pronunciation|lesson|assessment|unknown, evidence_message_id:int|None, explicit_pronunciation:bool)；teaching_policy(ctx:RequestContext, intent:TurnIntent, waiting:bool)->TeachingPolicy(allow_weave:bool, allow_pronunciation:bool, correction_scope:str)。

- [ ] **Step 1 — 行为测试/基线：** test_casual_does_not_start_lesson；test_question_or_audio_wait_suppresses_weave；test_no_default_pronunciation_feedback；test_english_error_still_corrected；test_agent_memory_cannot_enable_unsolicited_scoring。覆盖中文分享、英语错误、明确发音请求、用户自定义人设冲突。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 修改全部相关提示词和入口；系统教学约束优先于可编辑人设。程序门控只在已有明确意图时执行，unknown保守不织入复习。先提供策略接口与合成意图测试，不宣称靠关键词已完成任意自然语言识别；D2提供模型意图接入。旧发音GAP保留。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_teaching_policy.py -q；运行现有纠错/复习相关pytest。用固定20条提示评阅集检查模型行为，结构测试通过不等于真实模型一定遵守。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: define opt-in pronunciation and focused teaching policy`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task A2：明确学习事件，避免把停顿与照读记成掌握

**Files:** 新增 app/tutor/evidence.py、tests/test_learning_evidence.py；修改 app/tutor/models.py、app/extract.py、app/weave.py、app/review.py、app/schedule.py，必要时 app/prompts.py。

**Interfaces:** record_learning_event(db, event:LearningEvent)->str；LearningEvent含event_id、kind(explained/shadowed/hinted/independent_pass/spontaneous/fail)、source_message_id、gap_id可空、audio_ref可空、consent_scope可空、origin；同event_id幂等。

- [ ] **Step 1 — 行为测试/基线：** test_repeat_only_creates_no_gap；test_shadowing_does_not_extend_recall_schedule；test_hinted_is_not_independent；test_duplicate_event_not_counted_twice；test_no_audio_pronunciation_claim_rejected；test_legacy_gap_and_progress_preserved。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 保存解释/照读为过程证据，不调用回忆成功调度；独立回忆/提示回忆映射既有pass/hinted/spontaneous，不重写历史稳定度。发音评价必须指向所属账户、未删除、明确被用户指代的录音。ASR原结果和后续确认分开保存，实际纠偏执行在E2。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_learning_evidence.py -q；运行既有提炼/复习/垃圾箱测试，验证旧数据与撤销流程。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: distinguish learning exposure from demonstrated recall`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
