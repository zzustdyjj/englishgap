# 主分支整合与旧分支归档执行记录

> 使用 executing-plans 执行，结束时独立 review。用户已授权本地整合、归档与清理；不 push、不部署。

**Goal:** 以当前开发版为行为基线，审阅旧 main 的独有改动，将有效修复与历史统一到 main，保留 Jev 独立实验分支。

**Architecture:** 在现有隔离 worktree 的 codex/main-consolidation 分支完成真实双亲合并。不能用 ours 策略跳过 review，不能以重构恢复为由改变普通账户行为。已替代的实现记录原因；有意义的缺失修复带测试恢复。

**Tech Stack:** Git、Python/FastAPI、Node、现有本地 mock UI 检查。

**Spec:** 用户 2026-11-13 同意“本会话整理主分支，新会话开发 Jev”；本文件记录执行边界和证据。

## Global Constraints

- 基线 9682e8e3dddb724c3311b933b5f0cb7131367aa5；旧 main af83d185e9800d4266db363c6154a2bc8f50ef76。
- Jev 会话 01a1d53b-fe82-7f32-be0a-7b746be740c0，在 E:/Project/englishgap-voice-intent-jev 独立开发，不修改它的文件或分支。
- first001、mma、sunny 灰度及冻结语音资源保留；本轮不改线上服务或数据。
- 不覆盖用户未提交文件。分支先保存完整 SHA 与 archive/20261113-pre-consolidation 标签，并生成本地 bundle。
- 旧 worktree 若有未提交文件，不强删、不清空；可保留为归档目录并解除旧分支占用。
- 每个差异以最终行为和已有测试判断，不能凭提交标题或 patch-id 不同断言功能缺失。

## Review Focus

- main 的拆分模块/transport 与当前内联实现是否等效，有无漏掉生命周期修复。
- 普通账号前后端及冻结 WebSocket 不得在整合时悄悄升级。
- 重播、截图、消息垃圾箱、部分输出和上传附件要保留有效修复。
- 原主目录的文档、表格及未跟踪文件不得因 main 更新丢失。
- Jev 实验分支保持独立；归档不误删其分支或 worktree。

## Tasks

- [x] Task 1：核对另一个会话与独立目录，保存分支清单、归档标签和 bundle；建立整理分支。
- [x] Task 2：运行当前基线检查，审阅旧 main 的 21 个独有提交；建立逐项处置记录，再合并解决冲突。
- [x] Task 3：针对缺失行为先复现再修复，运行 Python、Node、账户隔离及相关 UI 检查；核对冻结文件不变。
- [x] Task 4：独立最终 review 并修复重要问题；完成合并提交，安全推进 main，保留用户文件。
- [x] Task 5：检查每个旧分支均已纳入 main 或有明确归档处置，解除旧分支占用并删除已归档旧分支；交付新 main SHA 与 Jev 同步方式。

## Progress / rulings

- 初查：14 个旧分支为当前版本祖先；main 与另三条旧分支有分叉。原生 Android 文件在旧 main 与当前开发版之间无差异。
- Ruling：本轮恢复有效行为，结构拆分仅在兼容当前教学/灰度接口时保留；避免为恢复旧结构而覆盖后续功能。
- 尚未验证线上状态；本轮没有线上动作。
- Task 2：21 个提交的处置见 docs/主分支整合记录_2026-11-13.md；保留实际双亲历史及旧文档，普通账户维护行为单独冻结。
- Task 3：scripts/check.py 最终完整通过（349 pytest）；Node、语法、4 组账户检查、缓存检查通过；OpenAPI/serializers 与当前基线一致，3 项 Edge mock UI 检查通过。
- Review：独立 reviewer 指出语音持久化异常应终止；补测试观察失败后修正，45 项相关测试通过，再跑完整检查通过。
- Ruling：复用当前工作目录；不删除含构建产物的旧 worktree，只解除分支占用。用户已授权本地合并与旧分支整理，不另外请求相同授权。
- Task 4：双亲合并提交 0c95e355992561a35b485b051f9e4a960ecd970d 已 fast-forward 到 E:/Project/englishgap 的 main。两份重名未跟踪文件先移入 output/consolidation-20261113/user-files 并校验 SHA256；原文档同内容，AGENTS 更新标准分支说明。主目录重新运行 syntax/cache 检查通过。
- Task 5：确认旧分支均为 main 祖先且 SHA 与备份一致后，用 branch -d 删除 18 个旧开发分支及临时整合分支。现仅 main 和 codex/voice-intent-jev 两个本地分支。旧目录以 detached HEAD 保留缓存；未修改 Jev 目录。bundle 副本在主目录 output/consolidation-20261113，SHA256 与原包一致。
