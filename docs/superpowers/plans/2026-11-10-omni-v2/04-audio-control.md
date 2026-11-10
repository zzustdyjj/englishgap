# D 日常对话音频研究与精细控制执行计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans after the user approves the master plan. Track each step below.

**Goal:** 完成自然语言控制原声、多步骤等待、打断改口的完整用户链路。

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

0/A/C；这是核心依赖最多的类别，任务按D1→D2→D3执行。

## Task D1：句子原声索引与实际播放位置

**Files:** 新增 app/tutor/audio.py、app/api/tutor_audio.py、static/tutor-audio.js、tests/test_tutor_audio.py、tests/tutor_audio.cjs；修改 app/tutor/contracts.py、app/tutor/models.py、app/main.py 的_spoken_reply、app/realtime_voice.py、static/index.html、static/app.js。

**Interfaces:** 在app/tutor/contracts.py定义AudioTargetRef(message_id可空, sentence_id可空, relation:last_heard|explicit, quote可空)；AudioSentence(id:UUID, reply_id:UUID, message_id可空, ordinal:int, text, file_path, duration_ms, complete:bool)；save_sentence(db, reply_id, ordinal, text, pcm:bytes, rate:int)->AudioSentence；resolve_audio_target(db, ref:AudioTargetRef, playback:PlaybackCursor)->ResolvedAudio(sentence_ids, start_ms可空, end_ms可空, resolution:exact|whole_message|needs_clarification)。PlaybackCursor含device_id/call_id/reply_id/sentence_id/offset_ms/sequence/ended；由前端回报，校验归属和单调序号。

- [ ] **Step 1 — 行为测试/基线：** test_last_heard_not_last_generated；test_partial_sentence_not_claimed_complete；test_before_message_saved_id_stable；test_deleted_and_cross_tenant_audio_denied；test_legacy_message_no_fake_word_boundary；test_pitch_preserved_slow_replay。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 每句合成完成即时持久化并保留流式播放，消息保存后关联稳定ID。新增GET /api/tutor/audio/{sentence_id}鉴权音频入口；播放游标通过现有WS控制消息playback上报。原声重播用音频元素preservesPitch并验证Android；旧消息可整条播放，不按字符比例切词。垃圾箱期间停用引用，恢复后可用，过期清理防悬挂文件。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_audio.py -q；node tests/tutor_audio.cjs；浏览器对比原声与慢放时长，并实机听音高；无法实机就标未验收。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: index tutor speech by sentence and heard position`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task D2：自然语言动作计划与实时工具能力验证

**Files:** 新增 app/tutor/planner.py、app/tutor/actions.py、scripts/probe_tutor_tools.py、tests/test_tutor_planner.py；修改 app/realtime_voice.py、app/main.py、app/tutor/contracts.py；报告docs/omni-v2/实时工具能力验证.md。

**Interfaces:** 复用D1的AudioTargetRef；ActionPlan(id, request_id, target, constraints, steps)；ActionStep(id, kind:replay|redemonstrate|explain|rephrase|pause|wait|update_preference, params)；validate_plan(db, plan)->ValidatedPlan；plan_request(ctx, playback, pending)->ActionPlan|ChatDecision|Clarification。ValidatedPlan为整体验证成功且已绑定当前账户与轮次的ActionPlan；ChatDecision含normal_reply与教学策略，Clarification含question与未解析的target/constraint。初始工程限制拟定为最多12步骤/单步重复最多5次/停顿0至10秒，超限解释并分批，不静默截断。

- [ ] **Step 1 — 行为测试/基线：** test_arbitrary_paraphrases_same_action；test_only_replay_has_zero_tts_calls；test_no_chinese_and_no_preface；test_unknown_action_requires_explicit_fallback；test_target_owned_by_current_user；test_bad_plan_no_partial_preference_write；test_old_tool_result_cannot_start_new_turn。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 先用固定语音/文字样本验证当前实时模型工具调用是否可用、是否先吐多余文字、是否可取消，并比较普通回答延迟。选通过的路线接入，失败按总计划备用路线实测。动作校验放后端，模型不可指定任意文件路径；先校验全计划再提交偏好操作。常规聊天不强制输出一大段JSON；weave意图门控随路线在生成前或受控响应阶段生效，旧注入上下文也必须撤除/更新。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_planner.py -q；隔离数据运行python scripts/probe_tutor_tools.py --help后按明确参数验证；记录模型/配置/普通聊天和控制请求时序/失败事件。决策门：禁止解释样例必须无语音泄漏，取消后不得执行旧动作。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: validate natural language tutor action plans`。文档/基线任务没有业务改动时不制造无意义失败测试。

## Task D3：统一执行器、等待与打断后修改

**Files:** 新增 app/tutor/execution.py、static/tutor-player.js、tests/test_tutor_execution.py、tests/tutor_player.cjs、scripts/ui_checks/tutor_control.py；修改 static/app.js、static/live-voice.js、app/realtime_voice.py、app/main.py。

**Interfaces:** start_plan(db, plan:ValidatedPlan, ctx)->ExecutionState；on_playback_event(db, ctx, plan_id, step_id, event_id, status:started|ended|failed)->ExecutionState；interrupt_plan(db, ctx, plan_id, cause, revision)->ExecutionState；状态ready/running/waiting/completed/cancelled/failed。所有音频任务标source_turn+plan_id+revision；wait保存目标和待完成目标，不预生成用户答案之后的评价。

- [ ] **Step 1 — 行为测试/基线：** test_replay_twice_then_wait_after_actual_ended；test_duplicate_ended_does_not_advance_twice；test_speed_change_revises_same_target；test_cancel_stops_pcm_gap_clip_and_tts；test_stale_generation_ignored；test_reconnect_no_auto_resume；test_expected_answer_generates_followup_only_after_input；test_change_topic_restores_anchor_without_forcing_old_task。
- [ ] **Step 2 — 确认缺口：** 用下列命令中对应的测试运行新用例；预期在尚未实现的行为断言处失败。已有基线应通过；如果失败原因是环境或旧缺陷，先记录，不把它当新测试已证明需求。
- [ ] **Step 3 — 实现：** 普通回复/GAP/精听/原声研究通过同一播放仲裁器占用输出，原有格式兼容。前端播放完成回执才推进wait，不能用服务端合成完成代替。打断先立即停声，新输入再决定修改或取消；后台计划与网络连接分离，断网标记中断，重连先展示状态不自动播放。保留研究前topic_anchor引用，不能盲删上下文。
- [ ] **Step 4 — 验证：** python -m pytest tests/test_tutor_execution.py -q；node tests/tutor_player.cjs；本地mock运行python scripts/ui_checks/tutor_control.py，复跑voice_completion/voice_stale_input/live_voice_states；完成‘两遍等待—改口—继续话题’真实手机演示。
- [ ] **Step 5 — 交付并本地提交：** 记录实现、实际测试、限制与功能开关；仅暂存本任务修改，提交信息建议 `feat: execute interruptible tutor audio plans with real playback acknowledgements`。文档/基线任务没有业务改动时不制造无意义失败测试。

## 类别完成条件

- [ ] 各任务行为可复现，已完成的断言有运行结果。
- [ ] 开关关闭或代码回退后，旧流程与原数据可继续使用。
- [ ] 总计划台账标明代码/真实模型/手机验证分别完成到哪一步。
- [ ] 给用户可试用的完整路径和限制；发布按总计划单独安排。
