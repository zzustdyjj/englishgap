# Jev 独立模块开发与接入边界

> 第二版更新（2026-11-13）：已在主目录完成独立策略、真实合成对照及审查修复，仍未接 App。新验证集过度等待从 v1 的 12/14 降到 v2 的 9/14，改善有限；有效等待判断未见抢话，v2 另有一次接口超时。不要启用生产。完整版本、分母及最终离线复算见 [第二版报告](jev-policy-v2-results-2026-11-13.md)。

> 主目录合并更新：用户已要求将实验工作合入 `E:/Project/englishgap` 的 `main` 并在主目录继续开发。源分支提交为 `37c93b0`；独立代码、测试和报告均保留。本文下方“独立目录”“等待同步 main”等描述为原交付阶段记录。App 接线仍未实施，已知过度等待问题仍未修复，合并不代表可以启用。忽略的本地配置及合成实测 JSON 已复制到主目录并校验一致，未提交、未重跑付费测试。

> 后续实测更新：新 Key 已成功调用 `jev-1.14.0`，64 次本机请求成功，中位延迟 282 ms。但现有决策链对合成参考场景仅匹配 14/29，存在明显的过度等待，不能直接接入线上。详情见 `docs/jev-live-benchmark-2026-11-13.md`。下文“未实测”描述为独立模块交付时的历史状态。

## 当前范围（2026-11-13）

- 指定基线：`9682e8e3dddb724c3311b933b5f0cb7131367aa5`。
- 实验分支：`codex/voice-intent-jev`；独立目录：`E:/Project/englishgap-voice-intent-jev`。
- 已将原目录未提交的计划原样带入。用户本轮仅授权独立适配器、判断规则、轮次控制器和测试；原计划中的主流程接线、前端、部署和灰度实验仍未执行。
- 当前模块没有任何生产导入点，没有改共享配置、数据库、冻结语音版本、账户名单或安卓端。不 push、不部署；主分支整理由另一个会话负责。

## 文件与使用

| 文件 | 职责 |
|---|---|
| `app/tutor/turn_intent.py` | 不可变输入快照、模型分数、显式版本化阈值、纯判断规则 |
| `app/tutor/jev_judge.py` | 官方 HTTP 协议、独立 Key、固定版本、截止时间、有限并发、结果校验 |
| `app/tutor/turn_controller.py` | 一个逻辑输入的状态机、版本失效、续说、唯一提交与失败恢复建议 |
| `scripts/probe_turn_intent.py` | 不联网、不访问数据库的合成事件回放 |
| `tests/test_jev_judge.py` 等三个新测试文件 | 协议 mock、规则边界、状态与异步竞争测试 |

适配器协议来源：[TypeSafe Quick start](https://docs.typesafe.ai/introduction/quickstart)，核对于 2026-11-13。测试中的 `jev-1.13.0` 来自官方示例，仅是协议 fixture；未验证该版本对账户的实际可用性。

```python
async with JevJudge(api_key, pinned_model) as judge:
    outcome = await judge.judge(snapshot, time.monotonic() + 1.5)
    if outcome.status == 'ok':
        decision = decide(snapshot, outcome.scores, experiment_policy)
        actions = controller.on_decision(decision)
    else:
        actions = controller.on_judge_failure(outcome.snapshot_key, outcome.status)
```

这是接线示意，尚未放进 App。每个服务工作进程/事件循环共享一个适配器实例（默认最多 4 个并发）；每个逻辑输入使用一个控制器。适配器同一输入只允许一个在途请求，满载返回 busy、不排队、不重试。控制器保留在途请求归属，续说只更新最新快照，旧请求回调后只调度最新版本。调用方必须为所有成功、失败和取消补回调，不能让在途标记悬挂；取消时不能关闭整个通话共用的适配器。

模型输入只有最近至多四条上下文、当前有序转写、此前等待状态和播放状态；不发送用户 ID、数据库 ID、音频或全量聊天。超预算返回 not_ready，不暗中截断当前表达。请求状态和 token 用量可统计，错误响应正文与密钥不写入返回对象。模块不自行读取环境中的 Key，也不会在导入时联网。

## 控制器契约

1. 全部事件时间统一使用单调时钟的秒；接入时先换算供应商音频时间，不能直接混入毫秒或日期时间。构造器支持注入时钟。`utterance_id` 必须在通话之间唯一，禁止跨账户复用控制器。
2. 新收音、有效转写更新立即增加 revision；重复事件不重复提交。转写按片段起点排序，原话与标点不改写。快照摘要同时绑定片段、上下文和控制状态。
3. `judge` action 才可发判断请求；静音不会循环调用。请求完成后的旧版本不能启动准备、释放新请求归属或提交。
4. `prepare` 只是可撤销建议；正式正文、工具或音频的首个外部副作用前必须再次 `try_commit(snapshot.key)`。它只成功一次；不代表已经实现客户端播放准入或数据库原子写入。
5. `new_topic_or_control` 通过 action.relation 和分段信息交给未来集成层。集成层必须分开保存旧未完草稿与新主题/控制请求，不能直接将 snapshot.text 当作一个语法句纠错。本模块保留信息但不操作数据库拆分。
6. 已 committed 的控制器不能被改写；再次开口返回 new_turn，由未来集成层创建下一控制器并保留前文关联。没有自动把已播放内容并回上一条。
7. 轻确认默认关闭。显式配置 check_in_after 才会在 waiting 返回一次 check_in，holding 不催问。该 action 必须走版本化的可撤销播放，不能直接调用普通回复。暂未批准的 6 秒不作为线上默认值。
8. 准备回答期间 8 秒无进展给出 slow 建议，15 秒给出 cancel_prepare/recoverable；有效生成进展刷新计时。恢复保留草稿，下一次开口可继续；并非自动重新发请求。未来网络/播放集成还必须真正撤销输出任务。
9. 片段数/文本/上下文/有声时长超限、明确转写失败、全空转写和断连保存为 incomplete 建议。全部停止收音后，某片段转写缺失超过 10 秒也给出 incomplete；晚到回调不再启动回复。收音超过容量时由集成层保留原始音频并恢复下一输入，不能把 resource_limit 当成用户表达完整。当前模块只管理文本和时间元数据，尚不管理 PCM 缓冲。

## 尚待主分支整理后做的工作

- 同步整理后的 main，解决冲突并重新回归；不得用实验目录覆盖 main。
- 接入前验证最近三账户门控；普通和新账户保持稳定版本。Jev shadow/on 只能服务端认证决定，并在通话内固定。
- 将草稿保存、纠错、GAP 整理和复习副作用绑定最新正式输入版本；未完句不能提前进入学习记录。
- 接入现有 WebSocket、音频所有权、客户端准入、实际收音缓存及看门狗。本轮不声称已解决 App 里的抢话或漏答。
- 安全配置独立 TypeSafe Key，先用合成文本核对可用模型和协议，再从阿里云测速。
- 使用人工标注的独立场景调阈值、测试中英混说/错误英语。当前测试里的 .85/.2 仅是明确标注的 fixture 阈值，不是校准结果。
- 真实模型准确率、真实首音频延迟、耳机/锁屏表现、账户隔离集成均未测试。当前回放用预设分数验证程序，不应当汇报为 Jev 理解能力测试。

## 本地验证命令

在实验目录执行：

```powershell
& 'E:\MiniConda\envs\englishgap\python.exe' -m pytest tests/test_turn_intent.py tests/test_jev_judge.py tests/test_turn_controller.py -q
& 'E:\MiniConda\envs\englishgap\python.exe' scripts/probe_turn_intent.py
```

这两个入口均不需要 Key、不调用真实模型、不接触真实数据库。

本轮验证结果：新增模块 53 项测试与现有语音合并、响应归属、插话门控、轮次策略共计 **75 passed**。只有现有 Starlette/httpx 测试客户端弃用警告。离线回放的 0.5、2、4、8、90 秒停顿场景全部通过；这些是控制器测试，模型调用数为 0。没有开展真实 Jev 测速或手机测试。
