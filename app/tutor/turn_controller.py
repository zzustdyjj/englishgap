"""Pure, single-logical-utterance controller for the Jev experiment.

No audio, persistence, model tasks or playback happen here. Returned actions are
proposals for a future event-loop integration. Times use one monotonic seconds
domain; do not mix provider audio milliseconds and wall-clock timestamps.
"""
from dataclasses import dataclass, replace
import math
import time

from .turn_intent import ContextMessage, IntentSnapshot, IntentDecision, TranscriptSegment


@dataclass(frozen=True)
class TurnAction:
    kind: str
    snapshot: IntentSnapshot
    reason: str = ''
    relation: str | None = None


class TurnController:
    def __init__(self, utterance_id: str, *, context: tuple[ContextMessage, ...] = (),
                 check_in_after: float | None = None, max_segments: int = 24,
                 clock=time.monotonic):
        # No automatic check-in unless explicitly configured by the experiment.
        if check_in_after is not None and (not math.isfinite(check_in_after) or check_in_after <= 0):
            raise ValueError('Invalid check-in interval')
        if type(max_segments) is not int or not 1 <= max_segments <= 24:
            raise ValueError('Invalid segment limit')
        self.utterance_id = utterance_id
        self.context = tuple(context)
        self.revision = 0
        self.state = 'receiving'
        self.explicit_wait = False
        self._parts: dict[str, TranscriptSegment] = {}
        self._inflight = None
        self._last_requested = None
        self._prepared = None
        self._relation = None
        self._check_in_after = check_in_after
        self._checked_in = False
        self._max_segments = max_segments
        self._clock = clock
        self._progress_at = None
        self._slow_notified = False
        self.snapshot  # Validate initial identity and context.

    @property
    def snapshot(self) -> IntentSnapshot:
        return IntentSnapshot(self.utterance_id, self.revision, tuple(self._parts.values()),
                              self.context, self.explicit_wait,
                              any(p.stop is None for p in self._parts.values()))

    def _action(self, kind, reason='', relation=None):
        return TurnAction(kind, self.snapshot, reason, relation)

    @property
    def _terminal(self):
        return self.state in ('committed', 'incomplete')

    def _invalidate(self):
        self.revision += 1
        self.state = 'receiving'
        self._prepared = None
        self._relation = None
        self._progress_at = None
        self._slow_notified = False
        # Keep in-flight ownership until its completion/failure callback. A new
        # snapshot replaces pending work implicitly, rather than queuing tasks.

    def _dispatch(self):
        snapshot = self.snapshot
        if not snapshot.within_budget:
            return self.close('resource_limit')
        if (snapshot.segments and not snapshot.receiving
                and all(p.text is not None for p in snapshot.segments) and not snapshot.text.strip()):
            return self.close('empty_transcript')
        if self._terminal or not snapshot.ready or self._inflight is not None or snapshot.key == self._last_requested:
            return ()
        self._inflight = self._last_requested = snapshot.key
        self.state = 'judging'
        return (self._action('judge'),)

    def on_speech_start(self, item_id: str, started: float):
        if self.state == 'committed':
            return (self._action('new_turn', 'already_committed'),)
        if self._terminal or item_id in self._parts:
            return ()
        part = TranscriptSegment(item_id, started, None, None)
        if len(self._parts) >= self._max_segments:
            return self.close('segment_limit')
        self._parts[item_id] = part
        self._invalidate()
        return (self._action('invalidate', 'new_speech'),)

    def on_speech_stop(self, item_id: str, stopped: float):
        part = self._parts.get(item_id)
        if self._terminal or part is None or part.stop is not None:
            return ()
        self._parts[item_id] = replace(part, stop=stopped)
        self._invalidate()
        return self._dispatch()

    def on_transcript(self, item_id: str, text: str):
        part = self._parts.get(item_id)
        if self._terminal or part is None or part.text == text:
            return ()
        self._parts[item_id] = replace(part, text=text)
        self._invalidate()
        return (self._action('preview'),) + self._dispatch()

    def on_transcript_failure(self, item_id: str):
        if self._terminal or item_id not in self._parts or self._parts[item_id].text is not None:
            return ()
        return self.close('transcript_failed')

    def on_decision(self, decision: IntentDecision):
        if self._terminal or decision.snapshot_key != self._inflight:
            return ()
        self._inflight = None
        if decision.snapshot_key != self.snapshot.key:
            return self._dispatch()
        if not self.snapshot.ready:
            return ()
        if decision.action in ('yield', 'help'):
            self.state = 'preparing'
            # Preserve the judged snapshot until commit; wait-state updates must
            # not change its hash between decision and output admission.
            self._prepared = self.snapshot.key
            self._relation = decision.relation
            self._progress_at = self._clock()
            self._slow_notified = False
            return (self._action('prepare', decision.reason, decision.relation),)
        if decision.action == 'hold':
            self.explicit_wait = True
        self.state = 'holding' if self.explicit_wait else 'waiting'
        return (self._action('wait', decision.reason),)

    def on_judge_failure(self, snapshot_key, reason='unavailable'):
        if self._terminal or snapshot_key != self._inflight:
            return ()
        self._inflight = None
        if snapshot_key != self.snapshot.key:
            return self._dispatch()
        self.state = 'holding' if self.explicit_wait else 'waiting'
        return (self._action('wait', reason),)

    def on_idle(self, now: float):
        if not math.isfinite(now):
            raise ValueError('Invalid clock')
        if self._terminal:
            return ()
        if self._parts:
            duration = sum((p.stop if p.stop is not None else now) - p.start
                           for p in self._parts.values())
            if duration > 120:
                return self.close('resource_limit')
            missing = [p for p in self._parts.values() if p.text is None and p.stop is not None]
            if not self.snapshot.receiving and any(now - p.stop >= 10 for p in missing):
                return self.close('transcript_timeout')
        if self.state == 'preparing':
            elapsed = now - self._progress_at
            if elapsed >= 15:
                return self.on_generation_failure(self._prepared, 'generation_timeout')
            if elapsed >= 8 and not self._slow_notified:
                self._slow_notified = True
                return (self._action('slow', 'generation_slow'),)
            return ()
        if (self.state != 'waiting' or self.explicit_wait or self._check_in_after is None
                or self._checked_in or not self.snapshot.ready):
            return ()
        last_stop = max(p.stop for p in self._parts.values())
        if now - last_stop < self._check_in_after:
            return ()
        self._checked_in = True
        return (self._action('check_in', 'offer_help_once'),)

    def on_generation_progress(self, snapshot_key):
        if self.state == 'preparing' and snapshot_key == self._prepared:
            self._progress_at = self._clock()

    def on_generation_failure(self, snapshot_key, reason='generation_failed'):
        if self.state != 'preparing' or snapshot_key != self._prepared:
            return ()
        self._prepared = self._progress_at = None
        self.state = 'holding' if self.explicit_wait else 'waiting'
        # Failure is recoverable; preserve the draft and allow fresh speech.
        return (self._action('cancel_prepare', reason), self._action('recoverable', reason))

    def try_commit(self, snapshot_key):
        if (self.state != 'preparing' or snapshot_key != self._prepared
                or snapshot_key != self.snapshot.key or not self.snapshot.ready):
            return ()
        self.state = 'committed'
        return (self._action('commit', relation=self._relation),)

    def close(self, reason='disconnected'):
        if self._terminal:
            return ()
        self.state = 'incomplete'
        self._inflight = self._prepared = None
        return (self._action('incomplete', reason),)
