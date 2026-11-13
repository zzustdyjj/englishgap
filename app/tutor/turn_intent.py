"""Experimental turn judgments. No DB, runtime configuration or teaching side effects.

Scores are provider signals, not calibrated accuracy. Callers must explicitly choose
and version thresholds; this module does not enable any production account.
"""
from dataclasses import dataclass
import hashlib
import json
import math


RELATIONS = ('continuation', 'revision', 'new_topic_or_control')
QUESTION_VERSION = 'jev-turn-v1'
QUESTION_VERSIONS = (QUESTION_VERSION, 'jev-turn-v2', 'jev-turn-v2.1')


def probability(value: object) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError('Expected a finite probability')
    return float(value)


@dataclass(frozen=True)
class ContextMessage:
    role: str
    content: str

    def __post_init__(self):
        if self.role not in ('user', 'assistant') or not isinstance(self.content, str):
            raise ValueError('Invalid context message')


@dataclass(frozen=True)
class TranscriptSegment:
    item_id: str
    start: float
    stop: float | None
    text: str | None

    def __post_init__(self):
        if not self.item_id or not math.isfinite(self.start) or self.start < 0:
            raise ValueError('Invalid segment start')
        if self.stop is not None and (not math.isfinite(self.stop) or self.stop < self.start):
            raise ValueError('Invalid segment stop')
        if self.text is not None and not isinstance(self.text, str):
            raise ValueError('Invalid transcript')


@dataclass(frozen=True)
class IntentSnapshot:
    utterance_id: str
    revision: int
    segments: tuple[TranscriptSegment, ...]
    context: tuple[ContextMessage, ...] = ()
    explicit_wait: bool = False
    receiving: bool = False
    playback_state: str = 'silent'

    def __post_init__(self):
        if not self.utterance_id or type(self.revision) is not int or self.revision < 0:
            raise ValueError('Invalid snapshot identity')
        object.__setattr__(self, 'segments', tuple(sorted(self.segments, key=lambda p: (p.start, p.item_id))))
        object.__setattr__(self, 'context', tuple(self.context))
        if len({p.item_id for p in self.segments}) != len(self.segments):
            raise ValueError('Duplicate segment identity')
        if self.playback_state not in ('silent', 'preparing', 'playing'):
            raise ValueError('Invalid playback state')

    @property
    def text(self) -> str:
        # Preserve the ASR wording and punctuation; the judge sees segment boundaries.
        return ' '.join(p.text for p in self.segments if p.text)

    @property
    def ready(self) -> bool:
        return (not self.receiving and bool(self.segments) and bool(self.text.strip())
                and all(p.stop is not None and p.text is not None for p in self.segments))

    @property
    def within_budget(self) -> bool:
        return (len(self.segments) <= 24 and len(self.text) <= 8000
                and len(self.context) <= 4 and sum(len(c.content) for c in self.context) <= 3000
                and sum((p.stop - p.start) for p in self.segments if p.stop is not None) <= 120)

    def state(self) -> dict:
        """Minimal vendor payload: no user IDs, database keys or other account data."""
        return {
            'context': [{'role': m.role, 'content': m.content} for m in self.context],
            'segments': [{'start': p.start, 'stop': p.stop, 'text': p.text} for p in self.segments],
            'prior_explicit_wait': self.explicit_wait,
            'playback_state': self.playback_state,
        }

    @property
    def key(self) -> tuple[str, int, str]:
        content = {'state': self.state(), 'receiving': self.receiving,
                   'items': [p.item_id for p in self.segments]}
        digest = hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return self.utterance_id, self.revision, digest


@dataclass(frozen=True)
class JudgeScores:
    complete: float
    yielding: float
    hold: float
    help: float
    model: str
    relation: str | None = None
    relation_probabilities: tuple[float, ...] = ()
    question_version: str = QUESTION_VERSION
    unfinished: float | None = None

    def __post_init__(self):
        for name in ('complete', 'yielding', 'hold', 'help'):
            probability(getattr(self, name))
        if not self.model or self.question_version not in QUESTION_VERSIONS:
            raise ValueError('Invalid judgment provenance')
        if self.question_version != QUESTION_VERSION:
            probability(self.unfinished)
        elif self.unfinished is not None:
            raise ValueError('Unexpected v2 signal in v1 judgment')
        values = tuple(self.relation_probabilities)
        object.__setattr__(self, 'relation_probabilities', values)
        if self.relation is None:
            if values:
                raise ValueError('Unexpected relation probabilities')
        elif self.relation not in RELATIONS or len(values) != len(RELATIONS):
            raise ValueError('Invalid relation')
        else:
            for value in values:
                probability(value)
            if not math.isclose(sum(values), 1, abs_tol=.001):
                raise ValueError('Invalid relation distribution')
            if values[RELATIONS.index(self.relation)] < max(values):
                raise ValueError('Relation does not match distribution')


@dataclass(frozen=True)
class IntentPolicy:
    high: float
    low: float
    version: str

    def __post_init__(self):
        probability(self.high); probability(self.low)
        if not 0 <= self.low < .5 < self.high <= 1 or not self.version:
            raise ValueError('Thresholds must be explicit and versioned')


@dataclass(frozen=True)
class IntentDecision:
    snapshot_key: tuple[str, int, str]
    action: str
    reason: str
    policy_version: str
    relation: str | None = None

    def __post_init__(self):
        if self.action not in ('yield', 'continue', 'hold', 'help', 'uncertain'):
            raise ValueError('Invalid action')
        if self.relation is not None and self.relation not in RELATIONS:
            raise ValueError('Invalid relation')


def decide(snapshot: IntentSnapshot, scores: JudgeScores | None, policy: IntentPolicy) -> IntentDecision:
    def result(action, reason, relation=None):
        return IntentDecision(snapshot.key, action, reason, policy.version, relation)

    if not snapshot.ready or not snapshot.within_budget or snapshot.playback_state == 'playing':
        return result('uncertain', 'input_not_ready')
    if scores is None:
        return result('uncertain', 'judge_unavailable')
    if scores.question_version != QUESTION_VERSION:
        return result('uncertain', 'question_version_mismatch')
    # An active wait is conservative. Contradictory latest-control judgments must
    # not release a wait, but a clear *new* help request may supersede an old one.
    if scores.hold >= policy.high:
        if scores.help > policy.low or scores.yielding >= policy.high:
            return result('uncertain', 'conflicting_control')
        return result('hold', 'explicit_wait')
    if scores.hold > policy.low:
        return result('uncertain', 'wait_unclear')
    relation = scores.relation
    if len(snapshot.segments) > 1:
        if relation is None or scores.relation_probabilities[RELATIONS.index(relation)] < policy.high:
            return result('uncertain', 'relation_unclear')
    if scores.help >= policy.high:
        if scores.yielding < policy.high:
            return result('uncertain', 'help_without_handoff', relation)
        return result('help', 'explicit_help', relation)
    if scores.help > policy.low:
        return result('uncertain', 'help_unclear', relation)
    if scores.complete >= policy.high and scores.yielding >= policy.high:
        return result('yield', 'ready_and_handed_over', relation)
    if scores.yielding <= policy.low:
        return result('continue', 'retains_floor', relation)
    return result('uncertain', 'ambiguous_boundary', relation)
