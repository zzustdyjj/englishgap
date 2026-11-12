# Semantic turns implementation plan

Goal: developer accounts first001/mma/sunny distinguish incidental sounds from intentional interruption; allow thinking and offer bounded contextual help. Ordinary accounts retain frozen backup code/data.

Architecture after provider probes: two fixed connections to the existing Qwen3.8 realtime API. Primary uses server_vad so short Yes/No answers remain valid. Auxiliary uses semantic_vad_ec only during actual playback, with no transcription or response generation. Never cancel audible output merely from RMS. Confirmed auxiliary speech transfers the floor and replays up to two seconds of onset. Preserve stable Bridge and static assets. Do not infer GAP/mastery from silence.

Evidence: fixed semantic VAD ignored a synthetic Yes; changing turn_detection after speech failed with pending-audio errors even after clear acknowledgment. Therefore dynamic mode switching and manual commit are rejected. Auxiliary detector configuration and combined two-connection filler/interruption/Yes flow passed actual provider probes using synthetic speech, without learning data writes. This adds a provider connection; actual billing and real headphone/noise accuracy are not yet measured.

- [x] Probe provider semantic VAD configuration and actual synthetic audio events (filler, explicit interruption, short answer, unfinished sentence); compare acoustic mode where needed.
- [x] Add tests before implementation: semantic negotiation, no local amplitude cancellation or loss of first words; waiting/explicit help/explicit thinking rules; stale playback/context and cancellation handling; no persistent interruption label.
- [x] Implement in new Bridge and developer frontend only. Keep successful ordinary replies prompt. Incomplete turns get bounded grace; explicit thinking gets longer/silent wait; no automatic periodic idle prompts. Brief help uses conversation context and existing realtime response, not a new API.
- [x] Run targeted Python, Node, browser and account routing checks; independently review changes.
- [x] Commit locally, create new recoverable server release, back up latest data, deploy to three accounts and verify stable cohort parity. Document limits (synthetic audio is not real headphone/lockscreen acceptance). Release 20261112-semantic-5d13529; public verification 3 developer / 8 stable accounts. See docs/自然接话与插话_2026-11-12.md.
