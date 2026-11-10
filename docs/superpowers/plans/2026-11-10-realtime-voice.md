# 实时语音迁移与测速

用户要求：改善说完后一直聆听、纠错迟到的体验；改用 qwen3.8-omni-flash-realtime，并实测响应速度。沿用既有安卓壳，不要求用户重新安装。

## 已核实

- 线上代码与本 worktree 的 app/main.py、app/correct.py、static/app.js 哈希一致；基线 4a0bccc（产品代码 942c88d）。主仓库还有未发布改动，不能直接整包发布 main。
- 当前是本地音量分段、整句上传、转写和回答并行、文字另行合成语音。纠错需等转写完成，再请求一次模型。
- 阿里云 2026-11-06 文档：新模型要求工作空间专属域名，支持 semantic_vad、16k PCM 输入、24k PCM 输出与输入转写。
- 服务器只有通用 dashscope 地址，尚无工作空间 ID。已向用户询问；取得之前不能声称真实接通或切换成功。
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

参考：https://www.alibabacloud.com/help/en/model-studio/omni-realtime-websocket-access
https://www.alibabacloud.com/help/en/model-studio/client-events
https://www.alibabacloud.com/help/en/model-studio/server-events
