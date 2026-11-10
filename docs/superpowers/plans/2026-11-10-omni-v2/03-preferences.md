# C 偏好与个性化难度执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 让明确要求以正确范围生效，先建立稳定的个性化基础，不擅自给用户精确评级。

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

0/A；模型解析接D2，真实音频参数接D1/D3。

## Task C1：有作用范围的偏好存储与合并

**Files:** 新增 app/tutor/preferences.py、tests/test_tutor_preferences.py；修改 app/tutor/models.py、app/memory.py。

**Interfaces:** PreferencePatch(operation_id, source_message_id, scope:turn|call|day|persistent, values, expires_at可空, turn_id/call_id/device_id按作用范围提供)；apply_preference(db, patch)->int版本号；resolve_preferences(db, ctx:RequestContext)->EffectivePreferences(values, provenance)。字段vocabulary/sentence_style/speech_rate/explanation_language/hint_level/pronunciation_check。

- [ ] **Step 1 — 行为测试/基线：** test_persistent_short_with_turn_exception；test_day_survives_disconnect_expires_local_midnight；test_call_override_does_not_cross_device；test_reset_or_account_switch_invalidates_session；test_duplicate_patch_is_idempotent；test_pronunciation_not_persistent_by_inference。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 优先级turn>call>day>persistent，同层按已提交版本；day默认账户时区Asia/Shanghai的自然日午夜，用户说‘这次通话’才随call结束。明示修改立即保存；模型推断只能建议，不改长期值。每字段附来源，允许恢复上个明确值。不修改profile_user原文。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_preferences.py -q；临时数据库进行两账户、两设备与跨午夜测试。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: persist scoped tutor preferences without cross-device leakage`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task C2：把偏好用于教学内容并验证可执行参数

**Files:** 新增 app/tutor/adaptation.py、tests/test_tutor_adaptation.py；修改 app/prompts.py、app/main.py、app/realtime_voice.py、app/tts.py。

**Interfaces:** build_adaptation_rules(profile:EffectivePreferences)->str；tts_capabilities()->TtsCapabilities(rate_range可空, supports_style:bool, supports_word_times:bool)；未经实测字段返回不支持。

- [ ] **Step 1 — 行为测试/基线：** test_current_request_overrides_profile；test_no_level_change_from_one_pause；test_unknown_vocabulary_size_not_fabricated；test_rate_request_not_silently_ignored；test_profile_applies_to_text_and_voice_paths。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 词汇/句式/语言/提示程度分别注入，默认不添加新评级页面。对现有TTS真实验证语速参数、音色与接口行为；支持则透传，不支持则由D的保音高播放实现可实现部分，并明确‘更清晰读法’不等于减速。本类结束只宣称已验证维度。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_adaptation.py -q；保存同文不同参数的诊断音频与时长，不写用户库；内容难度用固定样例人工核对。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: apply explicit learner preferences to tutor responses`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
