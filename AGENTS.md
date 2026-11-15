# 项目开发与发布约定

## 最新发布范围补充（2026-11-15）

- 用户明确授权 cheng 加入本会话开发版本。main 今后默认发布给 first001 和 cheng，两者同属 first001:8002 通道，数据仍按账户隔离；mma、sunny 和其他账户规则不变。
- 2026-11-16 再次确认两者绑定发布。新版夜间 GAP 整理也按两账户启用，分别使用自己的对话、附件、候选报告和入库记录。first001 的历史重整只属于该账户；cheng 从启用时的学习日开始使用新版夜间整理。
- 认证路由和后台任务归属已同步；详情见 docs/cheng开发版本开放_2026-11-15.md。下文“仅 first001”属于此前范围，以本节为准。

## 最新协作范围（2026-11-14 用户再次调整）

- 工作目录已整理为两个：`E:\Project\englishgap` / `main`；`E:\Project\englishgap-mma` / `codex/mma-development`。旧四个 worktree 已整体归档并注销登记，旧 Jev 分支已删除、历史标签保留；后文提及旧目录仅为历史记录。详情见 `docs/双开发目录整理_2026-11-14.md`。

- 开发分支1继续在主目录 main 开发，今后的改动只向 first001 发布，不再默认覆盖 mma、sunny。
- 用户已确认开发分支2的独立 worktree 交给另一开发者做功能更新，仅向 mma 发布。sunny 与普通账户不随任一开发流自动更新；在用户另行指定前保留各自当前版本。
- 双开发版本分流已于 2026-11-14 实施：first001 → englishgap-first001:8002，mma → englishgap-mma:8003；englishgap:8001 保留 inkstone 业务版本，服务 sunny 和其他账户。8004 只读认证路由；完整 HTTP/静态资源/WS 分流，启动与定时任务按账号过滤。初始两通道业务代码均为 0c23eca，不更改既有私教行为。详见 docs/双账户服务隔离_2026-11-14.md。
- 今后开发发布只能切换 /opt/englishgap/channels/first001/current 或 /opt/englishgap/channels/mma/current 对应通道；使用 /opt/englishgap/channel-runtime/20261114-v1/switch.py。禁止再执行旧 release 的全局 switch.py 或覆盖 englishgap.service；保留稳定通道与认证路由不变。共用账户库的结构迁移仍需兼容全部运行版本，不能视作隔离通道内的任意改动。
- 已通过会话工具向“开发分支2”同步；不得覆盖另一 worktree 的未提交文件或相互覆盖部署目录。后文三账户条款描述历史灰度机制，未来发布范围以本节和用户新指示为准。

## 默认按账户灰度发布（用户于 2026-11-12 明确要求）

- `first001`、`mma`、`sunny` 是默认开发测试账户。这是版本体验分组，不授予其他用户数据访问权或管理员权限。
- 今后功能更新、修复和行为调整默认只向这三个账户发布。其他账户（包括之后新注册的账户）保持最近一次获准全量发布的稳定版本。
- 只有用户明确要求“同步到所有账号”或等价授权后，才能全量发布；“部署”“更新”“开始做”本身不代表允许全量发布。
- 前端资源、后端 API、实时语音 WebSocket、后台任务和共享配置都要检查发布范围。不能只隐藏 UI，不能把新逻辑直接放进所有账户共用路径。
- 目前稳定基线是 2026-11-12 开发前备份，业务提交 `9e1f608`；`25b3eb5` 与该版本业务代码相同。完整备份 `/opt/englishgap/backups/pre-voice-development-20261112-134817`。
- 当前语音分流见 `app/voice_rollout.py`。冻结实现为 `app/realtime_voice_baseline.py` 和 `static/voice-baseline/`。该机制仅覆盖本轮语音改动，**不自动隔离未来所有功能**；增加其他功能前必须补齐对应账户隔离，或使用完整版本分流。稳定基线未经全量授权不得改写。
- 按服务器认证的账户选择版本，不能信任 URL 参数、本地存储或客户端自报身份。账户切换不得复用另一版本的前端缓存。
- 验证至少覆盖三个开发账户、一个普通账户、新注册账户、同一浏览器切换账户，以及相关后台/实时链路。
- 回退默认只回退代码，保留最新聊天、GAP、账户和附件；不得用旧备份覆盖持续产生的用户数据。

## 操作边界

- 保留本地提交，不自动 push。修改前核对分支和未提交文件，不覆盖用户文件。
- 统一开发入口为 `main`，标准目录 `E:\Project\englishgap`。Jev 独立模块及实测报告已从 `codex/voice-intent-jev` 合入；原 `E:\Project\englishgap-voice-intent-jev` 保留为历史副本，不再作为默认开发入口。启动任务先核实实际分支；本地主分支不等于服务器已部署版本。
- Jev A_listener 已获准接入三个开发账户试用；`app/voice_intent_rollout.py` 同时检查认证账户、`VOICE_INTENT_MODE=on` 和服务密钥，默认 off 保留之前的开发语音。普通账户仍冻结。线上密钥放独立 release 环境文件；`.env.jev.local` 被 Git 忽略，不提交或输出密钥，不在普通测试中调用付费 API。判断仍可能误判；具体限制和部署记录见 `docs/Jev接话灰度试用_2026-11-13.md`。
- 旧开发分支保存在 `archive/20261113-pre-consolidation/*` 标签；整合过程见 `docs/主分支整合记录_2026-11-13.md`。恢复的维护修复由 `app/maintenance_rollout.py` 认证分流，普通账户保留原行为；不要绕过门控调用新上传或语音实现。
- 服务器应用为 `englishgap`；不要改 `englishlogo` 或 `/opt/mindgap`。服务器数据留在服务器，不下载真实数据库或输出凭据。
- 2026-11-14 已部署 Kev A 版试用：`/opt/englishgap/releases/20261114-kev-a/code`，业务提交 `ae994f5`，`VOICE_INTENT_PROVIDER=siliconflow`，模型 `Kev-4b`；仍只向三个开发账户启用。不得因旧 Jev 文档写“未启用”误判线上状态。发布/回退记录见 `docs/Kev灰度部署_2026-11-14.md`。
- 随后的聊天交互灰度已部署到 `/opt/englishgap/releases/20261114-chat-ux/code`（`7257068`），保留上述 Kev 配置，详见 `docs/聊天交互打磨_2026-11-14.md`；这是目前最新运行目录，接手仍需现场核实。
- 用户允许本轮部署；以后是否部署按当轮授权判断。每次发布保留可回退版本并核对实际运行代码。
- 最新发布为 `/opt/englishgap/releases/20261114-rewrite-bounce/code`（`1ae6333`）：三个开发账户原位重写与边界回弹，保留 Kev 环境。说明及回退见 `docs/重写与边界回弹_2026-11-14.md`。早期缺少精确来源的合并学习记录会安全拒绝重写，不得绕过保护强删。
- 随后界面改成原气泡内编辑，最新运行目录为 `/opt/englishgap/releases/20261114-inline-rewrite/code`（`7834afa`）；上述账户灰度、数据保护及 Kev 配置不变。
- 最新界面发布 `/opt/englishgap/releases/20261114-tap-tools/code`（`48e67a3`）：开发账户轻点消息显示图标，长按恢复系统选字。详见 `docs/消息轻点操作_2026-11-14.md`；冻结前端未改。
- 最新后端修复发布 `/opt/englishgap/releases/20261114-voice-marker-fix/code`（`e38a6ff`）：解决意图语音 marker 的 kind 参数冲突，明确回答失败提示并补充脱敏代码位置日志。仍仅三个开发账户；详情见 `docs/语音回答动作冲突修复_2026-11-14.md`。
- 最新发布 `/opt/englishgap/releases/20261114-kev-recheck/code`（`9c95dc8`）：改进完整表达求助的 Kev 判断，静音六秒复核一次，仍不确定时仅简短追问，明确要求等待则尊重等待。仍只向三个开发账户启用；记录见 `docs/Kev完整意图与等待复核_2026-11-14.md`。
- 随后接话决策切换为端砚：`/opt/englishgap/releases/20261114-inkstone/code`（`0c23eca`），provider=inkstone，模型 intern-decision-4b，专用提示词在 `app/tutor/inkstone_prompt.py`。仅三个开发账户，主语音模型不变；Kev release 和凭据保留供回退。详见 `docs/端砚接话判断灰度_2026-11-14.md`。
