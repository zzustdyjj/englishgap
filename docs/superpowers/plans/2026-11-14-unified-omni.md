# 统一 Omni 回答与图片编辑实施计划

> 使用 executing-plans 在已授权 main 执行；最终一次独立只读审查。

**目标**：first001 新回答使用 Omni 原声；附图明确编辑发送，旧消息不补音频。
**架构**：实时端砚/续说流程不变。新增有限生命周期 Omni WS 适配器供明确提交的文字图片及开场回答使用；HTTP SSE 传字幕和 PCM，完成后保存 WAV。播放器优先消息原声，不再从文字自动合成。
**技术**：FastAPI SSE、websockets.sync、Pillow、现有原生/网页播放器。
**规格**：本会话用户确认的统一流程，并取消图片+实时录音入口；旧消息缺原声不发声。

## 约束与检查重点
- 仅 first001 发布；其他服务不动，不 push、不下载用户数据。
- 图片编辑暂停通话；转写不发送；明确发送后才回复。取消/完成恢复原有状态，保留静音。
- 端砚、VAD 等待参数不改。迟到回复/纠错不能覆盖删除或重写。
- 回答失败保留文字，不缓存半段音频，不切 TTS；所有音频共享播放所有权。
- 标签拓展不朗读；纠错/标签不阻塞第一段声音。

## 执行清单
- [x] 实测文字消息项、图片缓冲输入和 Tina PCM 输出。合成测试图 APPLE 红色方块识别成功；不使用用户数据。图片协议需要先发送静音音频缓冲（非用户录音），再提交图片。
- [x] 新增 app/omni_output.py：协议、图片缩放、完成校验、SSE保存，tests/test_omni_output.py 验证成功/失败/删除过期与账户开关。
- [x] app/main.py 明确提交与开场回复走统一适配器，status 提供开关；保存对应原声。旧纯文字朗读不再调用TTS。
- [x] static/app.js 图片进入编辑，截图边缘入口只开转写；暂停/恢复、防意外发送、原声朗读。浏览器检查通过。
- [x] 相关测试、一次只读审查，独立 first001 release 备份切换，公网资源与服务隔离验证。

## 实测记录
文字消息项首音817ms，合成图片首音858ms；都是单次合成案例，不代表真实端到端延迟。文字直接 response.create 无输入项失败，故正常使用 conversation.item.create；图片采用官方缓冲协议。旧消息补音频按用户最新要求取消。

参考：https://help.aliyun.com/zh/model-studio/client-events

## 完成记录
业务提交 71d3943。独立审查的三个问题均修复：补齐 welcome/旧消息接口原声、拒绝旧录音回答接口；首音事件不重新获取播放权；请求失败时编辑框保持暂停收音。浏览器竞态用例通过。

本地与服务器各33项相关后端检查通过；unified_omni 与 live_voice_resilience 浏览器检查通过。实际适配器文字/图片首音1174/850ms；临时库正式消息接口图片问答得到正确文字、15个PCM事件、226604字节24kHz WAV，无真实账户测试消息。

发布目录 /opt/englishgap/channels/first001/20261114-unified-omni，开关 VOICE_UNIFIED_OUTPUT=on；之前目录 gap-chip-clean 保留。
备份 /opt/englishgap/backups/accounts-20261114-235602-747942。
公网 first001 unified_audio=true、app.js哈希一致；mma/sunny=false，mma/stable/router PID保持260534/252665/254971。未进行手机实机验证。

回退代码（不回退用户数据）：
`python3 /opt/englishgap/channel-runtime/20261114-v1/switch.py first001 /opt/englishgap/channels/first001/20261114-gap-chip-clean`

## 使用验收
1. 普通实时通话：仍端砚判断完整意图，Omni直接回答；点扬声器播放同一段原声。
2. 通话中附图：显示图片和编辑框，实时收音暂停；可以点麦克风转写，文字可改，确认发送后才回答。
3. 图片回答自动出声（原先通话或转写提问）；完成播放恢复之前的通话。原先静音保持静音，手打且未通话时默认安静。
4. 旧消息无原声：提示没有原声，不补调Omni或TTS。已有旧TTS录音照原样播放。
5. 生成失败不缓存半段原声，不偷偷切TTS。当前图片协议使用200ms静音缓冲兼容图像传输，不采集或上传用户实时录音；保留最多三张最近图片，旧图通过文字问答承接。
