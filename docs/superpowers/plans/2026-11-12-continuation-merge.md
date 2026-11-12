# Continuation merge implementation plan

User approved merging resumed speech before correction and reply. Developer cohort only; no stable-code/data rewrite.

Design: a provider speech item is a segment, not necessarily a user message. Keep an unsealed utterance containing ordered segments. Default grace is 2.4 seconds after provider speech_stopped (the provider already waits about 0.8 seconds); explicit short answers use 0.4 seconds. New speech during grace resumes the same utterance and same UI caption. ASR fragments can arrive out of order. Seal only after the latest segment ended, grace expired and all ASR arrived; save one message/WAV, correct once, request one response. Preserve original words rather than silently correcting ASR. Tell the model through session instructions that the contiguous segments form one expression. Bound total capture and do not merge across a sealed response or deliberate interruption.

Files: new app/voice_utterance.py for segment order/grace/joining; app/realtime_voice.py for event lifecycle and final persistence; static/app.js for preview/resume state. New backend regression and browser test cover enjoying pause, delayed ASR, no per-segment corrections, short answers, and late/stale events.

- [x] Red tests for one utterance across two provider speech items.
- [x] Implement ordered assembly, finalization guard, single persistence/correction/reply and UI preview/resume.
- [x] Check real model with synthetic paused speech, targeted and full tests, account isolation, independent review.
- [x] Local commit, recoverable developer-only server release, verify actual cohorts and document rollback. No APK change.
