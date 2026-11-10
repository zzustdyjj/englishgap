# 实时语音迁移与测速

用户要求：改善说完后一直聆听、纠错迟到的体验；改用 qwen3.8-omni-flash-realtime，并实测响应速度。沿用既有安卓壳，不要求用户重新安装。

## 已核实

- 线上代码与本 worktree 的 app/main.py、app/correct.py、static/app.js 哈希一致；基线 4a0bccc（产品代码 942c88d）。主仓库还有未发布改动，不能直接整包发布 main。
- 当前是本地音量分段、整句上传、转写和回答并行、文字另行合成语音。纠错需等转写完成，再请求一次模型。
- 阿里云 2026-11-06 文档：新模型要求工作空间专属域名，支持 semantic_vad、16k PCM 输入、24k PCM 输出与输入转写。
- 最初服务器只有通用 dashscope 地址；用户后续提供正确工作空间后，已真实接通五款实时模型。详见 docs/实时语音模型实测_2026-11-10.md。App 尚未接入。
- 当前 ADB 无设备；用户确认使用首页通话入口，纠错存在但慢。此次录音不结束的具体手机端原因尚未确认。

## 方案

服务器代理模型 WebSocket，复用手机原生 PCM 和网页播放队列。鉴权和账户作用域在 WebSocket 上显式执行，密钥留在服务器。以服务端 semantic_vad 判断开始/结束，回复直接播放模型音频。原有文字、资料、GAP、截图流程必须保持。

不选择仅改 VOICE_MODEL 字符串：Realtime 不是 Chat Completions 协议。也不选择继续整句上传冒充真正实时。

## 步骤与验收

1. 编写可独立运行的测速脚本：相同 16k WAV、相同简短教学指令，比较旧链路与新模型；分开报告建连、说完到转写/首字/首声/完成，失败也记录。不写学习数据库。
2. 取得工作空间地址，先验证 session.created、session.updated、输入转写、首段音频、response.done；只握手不算成功。若无法接通，保留现网并给出可复现阻碍。
3. 接入实时代理与前端状态机。单会话单当前回复；打断取消旧音频，迟到事件只更新所属消息；断线/权限/无 PCM/超时可见并结束等待；重连不自动重播旧录音。
4. 转写到达后独立启动纠错；纠错不能阻塞语音完成。消息和 GAP 后续整理仍按账户保存。
5. mock 覆盖启动后取消、无输入帧、语音开始/结束、插话乱序、断网和纠错迟到；既有 voice_completion、voice_stale_input、voice_replay、voice_bargein 保持通过。
6. 配置备份后部署窄提交，检查公网静态文件、服务状态、真实新模型首声。没有手机时明确实机未验收，不以 mock 替代。

## 执行记录

- 基线：voice_bargein、edge_voice、voice_completion、voice_stale_input 通过；无生产改动。
- 纠错独立短句预热后分别 1.94s / 0.71s。第一次独立进程 6.82s 含首次 LiteLLM 导入，不当成生产延迟。
- 当前进行步骤 1；步骤 2 等工作空间地址。
- 步骤 1 已完成：scripts/realtime_probe.py 支持 legacy / manual / semantic_vad / server_vad；tests/test_realtime_probe.py 五项离线检查通过。仅离线模拟确认事件时序，不代表新模型接通。
- 服务器使用 first001 已有的 1.35 秒有效语音片段（去掉旧录音尾部静音），相同简短教学指令对照两次：旧链路转写 3409 / 1829ms，首字 3409 / 2501ms，首声 3409 / 3073ms，完成 3411 / 3165ms。已包含本地 1000ms 停顿，不包括手机上传和公网往返；未携带完整用户画像/历史，不能当成真实长对话延迟。
- 测速脚本只读既有录音；未写入学习数据库，未改线上 .env，未重启生产服务。服务器诊断脚本位于 /opt/englishgap/diagnostics/realtime_probe.py。
- 用户询问工作空间属于哪种配置：已说明是百炼模型服务配置，非 ECS 服务器配置；不需要用户提供密钥。步骤 2 仍待工作空间 ID / 专属 URL，步骤 3–6 尚未执行。
- 后续用户提供北京地域工作空间地址：两次真实 WebSocket 握手均被 HTTP 403 / Endpoint.AccessDenied 拒绝。带 X-DashScope-WorkSpace 的定位请求返回 HTTP 400 / InvalidParameter，明确提示头里的空间与 API Key 绑定空间不匹配；OpenAI-Beta 头不解决问题。
- 同一地址模型列表：不带凭证 401，带现有凭证 200 且包含目标模型；因此能列出模型不能证明 Realtime 调用授权通过。没有发生新的语音模型推理，不能提供新模型延迟。
- 已请用户提供现有 Key 所属空间的 API Host，或在本地配置对应工作空间的 REALTIME_API_KEY（不在聊天发密钥）。诊断脚本支持单独 REALTIME_API_KEY，不替换现网 LLM_API_KEY；握手错误只输出状态码和错误码。线上配置仍未修改。

参考：https://www.alibabacloud.com/help/en/model-studio/omni-realtime-websocket-access
https://www.alibabacloud.com/help/en/model-studio/client-events
https://www.alibabacloud.com/help/en/model-studio/server-events

### 后续状态：模型横向对比完成

- 用户追加“多换几个模型试一下”。已完成 3.8 Omni、3.5 Omni Flash/Plus、Audio 3.1 Flash/Plus 对比，正确工作空间与现有 Key 可正常调用。
- 步骤 1–2 完成；步骤 3–6 仍未执行，不得把诊断调用称为 App 已切换或鲁棒性 bug 已修复。
- Ruling: 先完成用户追加的多模型与噪声对比；原方案的 semantic_vad 默认配置不能原样部署。固定加噪样本中它反复不触发开始，server_vad 配置四次成功，因此接入默认模式候选改为 server_vad、threshold=0.5、silence_duration_ms=800。真实手机和持续背景噪声仍需验证。
- 测速脚本独立审查指出提前断句与长录音等待期限问题，均补充失败测试后修正；12 项测试通过，已有成功事件轨迹审计未发现受这两项问题影响的结果。


### 接入实施（2026-11-10）

- Ruling: 实时 PCM 输入 + 模型流式文字 + 现有逐句 TTS。直接模型音频无法安全地混排现有 GAP/精听播放指令；保留动作解析、隐藏标记与顺序播放。代价是首声时间包含 TTS，不能沿用直出音频的 1.15 秒成绩。
- 默认 server_vad，静音 800ms。图片对话及挂载截图继续兼容上传链路；不声称截图也走实时模型。实时纠错独立落库，不再阻塞本轮完成。
- 接入显式同源/账户鉴权、每账户连接上限、输入帧长度限制、无帧/无结束/无回答超时、断线提示。新轮打断旧播放，迟到事件绑定原消息。
- 增加等待、收音、处理、回答、暂停、连接、异常的文字和形状差异；未改安卓，网页更新即可生效。
- 修复 GAP 原声未等待 PCM 回答结束的混音遗漏；添加 UI 回归。
- 隔离服务器目录 /opt/englishgap/diagnostics/live-candidate，独立临时库，无学习账户数据复制。真实模型首声 1524ms（固定合成语音样本，服务器链路，不含手机网络），转写/回答/录音保存成功。进程启动需 LITELLM_LOCAL_MODEL_COST_MAP=True，避免诊断进程联网取价目表的第三方库初始化竞态。
- 部署尚待最终审查。手机未连接，不能视为实机验收。

- 最终独立审查指出主动结束/重播时 busy 归属遗漏；已独立追踪 liveBusyTurn，主动结束清理未完成占位，旧回包不能解除新轮忙状态；补充 UI 检查通过。


### 部署结果

- 代码提交 93d1279 已通过 release.sh 部署（2026-11-10 20:45），无 push。
- .env 启用 REALTIME_MODEL=qwen3.8-omni-flash-realtime 和工作空间专属 WS 地址；原 VOICE_MODEL 留给截图兼容链路。Nginx 增加 WebSocket Upgrade 转发。
- 配置备份：/opt/englishgap/backups/realtime-config-20261110-204519。部署脚本另行备份应用与数据；未下载数据库。
- 157 项 pytest 通过（1 项既有 Starlette 弃用警告）；live_voice、voice_bargein、edge_voice、voice_completion、voice_stale_input、live_voice_states 检查通过。
- 部署代码在隔离临时库上实测两轮实时语音，含暂停/恢复与上下文更新：首 PCM 1689ms / 1618ms；纠错到达；录音保存长度 5.96s / 6.18s；无用户数据写入。
- 公网 app.js/live-voice.js/style.css 与提交一致（换行符归一化比较），未登录 WS 握手返回 403，服务 active。
- ADB 无设备。真实手机网络、耳机、锁屏长时间通话未验收；用户反馈的那一次录音丢失无法反推确定根因。支持超时可见提示，但不宣称所有噪声环境不会误触发。
