from dataclasses import replace

import pytest

from app.tutor.turn_intent import (
    IntentSnapshot, TranscriptSegment, ContextMessage, JudgeScores, IntentPolicy, decide,
)


POLICY = IntentPolicy(high=.85, low=.2, version='fixture-only')


def snapshot(text='Why for?', **kwargs):
    return IntentSnapshot('turn-1', 1, (TranscriptSegment('s1', 0, 1, text),), **kwargs)


def scores(complete=.99, yielding=.99, hold=.01, help_=.01, **kwargs):
    return JudgeScores(complete, yielding, hold, help_, model='jev-1.13.0', **kwargs)


@pytest.mark.parametrize('values,action', [
    ({}, 'yield'), ({'complete': .1, 'yielding': .1}, 'continue'),
    ({'complete': .99, 'yielding': .1}, 'continue'),
    ({'hold': .99, 'yielding': .1}, 'hold'),
    ({'help_': .99, 'complete': .1}, 'help'),
    ({'help_': .99, 'hold': .99}, 'uncertain'),
    ({'yielding': .5}, 'uncertain'),
])
def test_policy_routes_scores_without_correcting_grammar(values, action):
    assert decide(snapshot(), scores(**values), POLICY).action == action


@pytest.mark.parametrize('text', ['No.', '嗯', '为什么这里用 for？', 'Wait me a minute.'])
def test_complete_meaning_is_not_grammar_or_length(text):
    s = snapshot(text, context=(ContextMessage('assistant', 'Did you go alone?'),))
    d = decide(s, scores(), POLICY)
    assert d.action == 'yield' and d.snapshot_key == s.key
    assert s.text == text


def test_fail_closed_pending_audio_missing_scores_and_budget():
    for s in [replace(snapshot(), receiving=True),
              replace(snapshot(), segments=(TranscriptSegment('s1', 0, 1, None),)),
              snapshot('x' * 8001), snapshot('')]:
        assert decide(s, scores(), POLICY).action == 'uncertain'
    assert decide(snapshot(), None, POLICY).action == 'uncertain'


def test_explicit_hold_can_be_released_by_latest_help_and_not_stale_prefix():
    s = snapshot('先别说。现在告诉我吧', explicit_wait=True)
    assert decide(s, scores(help_=.99), POLICY).action == 'help'
    assert decide(s, scores(hold=.99, yielding=.1), POLICY).action == 'hold'


def test_relation_requires_clear_probabilities():
    s = replace(snapshot(), segments=(TranscriptSegment('a', 0, 1, 'I went'),
                                     TranscriptSegment('b', 3, 4, 'to school')))
    assert decide(s, scores(), POLICY).action == 'uncertain'
    good = scores(relation='continuation', relation_probabilities=(.95, .03, .02))
    assert decide(s, good, POLICY).action == 'yield'
    assert decide(s, replace(good, relation_probabilities=(.4, .3, .3)), POLICY).action == 'uncertain'


def test_invalid_scores_and_policy_rejected():
    for value in [float('nan'), float('inf'), -1, 2, True]:
        with pytest.raises(ValueError):
            scores(complete=value)
    with pytest.raises(ValueError):
        IntentPolicy(high=.2, low=.85, version='bad')


def test_snapshot_is_ordered_and_identity_changes_with_text():
    s = IntentSnapshot('u', 1, (TranscriptSegment('b', 3, 4, 'world'),
                                TranscriptSegment('a', 0, 1, 'hello')))
    assert s.text == 'hello world'
    assert s.key != replace(s, revision=2).key
    assert s.key != replace(s, segments=(TranscriptSegment('a', 0, 1, 'bye'),)).key
