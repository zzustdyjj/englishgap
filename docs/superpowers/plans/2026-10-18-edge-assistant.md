# Edge assistant implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement task-by-task; one independent whole-branch review before release.

**Goal:** Persistent edge handle outside Saturn, screenshot then automatic microphone, and uninterrupted existing calls after Home.

**Architecture:** A special-use foreground service owns the idle handle independently of the microphone service. A transparent, user-invoked activity obtains screen/microphone permission, captures one frame through a short-lived MediaProjection service, then hands it to the existing web conversation. Native AudioRecord supplies PCM to the existing web VAD/request pipeline, including while the web activity is stopped.

**Tech Stack:** Java/Android 23–35, Capacitor, native JS, existing FastAPI image+voice endpoint.

**Spec:** User-approved discussion in this chat (2026-10-18): inward swipe opens menu; screenshot asks about current screen, auto-listens after successful capture; standby has no recording; ending call leaves handle; Home preserves calls; install on connected phone.

## Global constraints

- Keep com.saturn.english identity and existing signing/data; install -r; no server configuration changes.
- Existing current-scene answer/GAP recording pipeline remains authoritative.
- Idle does not capture audio or screen. Screenshot consent cancellation must not start a call.
- Visible controls accept input during animation; drag cancel never clicks.
- Run scripts/ui_checks before and after; official APK has no WebView debugging.

## Review focus

- Repeated capture / cancellation / permission denial leaves no microphone or projection behind.
- Start/end while microphone initialization or conversation load is pending cannot revive a stopped call.
- Idle starts without RECORD_AUDIO and never holds an audio wake lock.
- Native events arriving before web initialization are consumed once; failed voice sends preserve screenshot.
- Returning to App, rotating, and closing the handle release stale windows and keep real call state.

### Task 1: Persistent edge UI

Files: BubbleManager.java, EdgeHandleView.java, EdgeService.java, MainActivity.java, AndroidManifest.xml, BubbleOverlayTest.java.

- [x] Write native assertions for narrow idle handle, inward swipe, screenshot action and call-end returning to standby; run against installed 1.0.4 and observe missing behavior.
- [x] Implement quiet handle with inward swipe / vertical reposition, warm menu, independently owned standby foreground service, foreground visibility and explicit hide control.
- [x] Verify native build and instrumented gesture/lifecycle checks.

### Task 2: Capture and microphone bridge

Files: CaptureActivity.java, ScreenCaptureService.java, EdgeInbox.java, NativeMicrophone.java, IrisService.java, IrisPlugin.java, static/app.js, tests/edge_voice.cjs.

- [x] Write JS tests for screenshot-before-listen, stale async cancellation, native PCM decoding and screenshot failure; observe missing behavior.
- [x] Implement one-shot projection with permission/timeout cleanup; use visible transparent activity to prepare microphone service, never bypass OS permission rules.
- [x] Feed native PCM through existing VAD and voice+image request. Keep web browser recording path. End/cancel invalidates in-flight starts. Retained inbox delivers one current capture; success/failure acknowledgement closes transient activity.
- [x] Verify new tests and full Python/JS suites; validate real native background PCM and capture cleanup on phone.

### Task 3: Release and acceptance

Files: settings/overlay copy in static/app.js, app/build.gradle, handoff/README.

- [x] Expose enable/disable edge handle, bump 1.0.5/code6, document actual behavior and verification limits.
- [x] Run pre-existing UI checks again plus capture/voice checks, review full diff independently and resolve material findings.
- [ ] Commit task paths, ff-only main, deploy web changes, build official APK, verify certificate/debug setting, install -r and exercise Home/edge/capture/cancel/end on phone.
- [ ] Stop test servers, remove test-only APK and archive worktree after successful handoff.

