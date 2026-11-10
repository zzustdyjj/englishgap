# E 防抢话、听音拆解与发音证据执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 在可测量的边界内减少抢话和误识别，并让听音解释/发音指导依赖对应录音。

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

A/C/D；不承诺一次更换VAD即可解决所有环境。

## Task E1：停顿策略对照与可回退接入

**Files:** 新增 app/tutor/endpointing.py、tests/test_tutor_endpointing.py、scripts/probe_tutor_endpointing.py；修改 app/realtime_voice.py、static/live-voice.js；保存docs/omni-v2/语音端点策略对照.md。

**Interfaces:** EndpointPolicy(mode:current|semantic_candidate, base_silence_ms:int, max_wait_ms:int, prompt_on_stall:bool)；choose_endpoint_policy(profile, capabilities)->EndpointPolicy。初始对照沿用当前server_vad 800ms，候选参数只能在报告验证后启用；评估记录speech_end_truth/response_start/false_trigger/missed_turn。

- [ ] **Step 1 — 行为测试/基线：** test_hesitation_not_auto_gap；test_stall_without_permission_no_answer_hint；test_silence_never_waits_forever；test_fallback_no_duplicate_submit；test_disconnect_no_replay；test_policy_does_not_change_long_term_level。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 固定样例包含完整短句/半句长停顿/犹豫词/自我修正/持续噪声/外放回声/后台分帧；每条件至少3轮对照，汇报中位数和尾延迟而非最佳一次。候选必须减少句中截断且不引入漏句或重复提交；若存在取舍先保留当前默认并提交结果。递词需用户请求或已开启偏好，超时提示不自动建GAP。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_endpointing.py -q；隔离运行probe并人工标注真实语句终点；手机耳机/外放各测，设备缺失则该项未验收。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: add measured and reversible speech endpoint policies`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task E2：原声分析、词段定位和上下文纠偏证据

**Files:** 新增 app/tutor/audio_analysis.py、tests/test_tutor_audio_analysis.py；修改 app/tutor/audio.py、app/tutor/evidence.py、app/tutor/planner.py、app/prompts.py。

**Interfaces:** analyze_audio(db, request:AudioAnalysisRequest)->AudioAnalysisResult；request含purpose:listening_explanation|pronunciation_check|transcript_confirmation、target_audio_id、requested_aspects、consent_source_message_id；result含claims/evidence_spans/uncertainty/transcript_candidates。align_words(audio_id,text)->WordAlignment(tokens,start_ms,end_ms,confidence,method)，只在用户要求局部原声时懒计算。

- [ ] **Step 1 — 行为测试/基线：** test_wrong_recording_not_valid_evidence；test_no_audio_no_pronunciation_verdict；test_actual_ungrammatical_speech_not_rewritten_as_asr_fix；test_no_alignment_offers_new_demo_not_fake_crop；test_quote_occurs_twice_requires_disambiguation；test_corrupted_audio_returns_uncertainty；test_boundary_crop_preserves_target_word。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 分析对应实际文件，目标由D索引而非模型凭空给路径。保留original_transcript和用户确认后的resolved_transcript、来源；不覆盖原文抹平语法错误。对齐失败/词边界不可靠可重新示范，明确其不是原声。对齐不放在所有聊天热路径；TTS读法参数/SSML仅用实测支持能力。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_audio_analysis.py -q；使用有授权的固定录音人工核听，对照ASR错与真实语言错，不能只凭另一模型评价。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: ground listening guidance and pronunciation feedback in audio evidence`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
