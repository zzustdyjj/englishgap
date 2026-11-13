from dataclasses import replace

import pytest

from app.tutor.turn_intent import IntentPolicy, JudgeScores, TranscriptSegment, decide
from test_turn_intent import snapshot, scores


POLICY = IntentPolicy(.85, .2, 'v2-initial')


def v2_score(**changes):
    fields = dict(complete=.95, yielding=.95, hold=.03, help=.01,
                  unfinished=.03, model='jev-1.14.0', question_version='jev-turn-v2.1')
    fields.update(changes)
    return JudgeScores(**fields)


def decide_v2(*args):
    from app.tutor.turn_intent_v2 import decide_v2 as implementation
    return implementation(*args)


def test_midrange_help_does_not_veto_a_complete_question():
    s = snapshot('What does fresh mean?')
    assert decide(s, scores(complete=.92, yielding=.94, help_=.77), POLICY).action == 'uncertain'
    assert decide_v2(s, v2_score(complete=.92, yielding=.94, help=.77), POLICY).action == 'yield'


def test_relation_uncertainty_does_not_block_latest_release_or_fabricate_relation():
    s = replace(snapshot(explicit_wait=True), segments=(
        TranscriptSegment('a', 0, 1, '先别说，让我想想。'),
        TranscriptSegment('b', 5, 6, '好了，你告诉我吧。')))
    result = decide_v2(s, v2_score(help=.89, yielding=.92, hold=.08,
        relation='new_topic_or_control', relation_probabilities=(.30, .29, .41)), POLICY)
    assert result.action == 'help' and result.relation is None


@pytest.mark.parametrize('fields,expected', [
    ({'unfinished': .95}, 'continue'),
    ({'unfinished': .5}, 'uncertain'),
    ({'hold': .95, 'yielding': .05, 'help': .5}, 'hold'),
    ({'hold': .95, 'help': .95}, 'uncertain'),
    ({'hold': .5}, 'uncertain'),
    ({'help': .95, 'complete': .1, 'unfinished': .95}, 'uncertain'),
    ({'help': .95, 'complete': .95, 'unfinished': .5}, 'uncertain'),
    ({'help': .95, 'yielding': .1, 'complete': .1}, 'continue'),
    ({'yielding': .1}, 'continue'),
    ({'complete': .5}, 'uncertain'),
])
def test_control_and_unfinished_evidence_take_precedence(fields, expected):
    assert decide_v2(snapshot(), v2_score(**fields), POLICY).action == expected


@pytest.mark.parametrize('s', [snapshot(receiving=True), snapshot(playback_state='playing'),
    replace(snapshot(), segments=(TranscriptSegment('a', 0, 1, None),)), snapshot('x' * 8001)])
def test_unready_input_never_replies_even_with_high_scores(s):
    assert decide_v2(s, v2_score(), POLICY).action == 'uncertain'


def test_version_mismatch_fails_closed_in_both_directions():
    assert decide_v2(snapshot(), scores(), POLICY).reason == 'question_version_mismatch'
    assert decide(snapshot(), v2_score(), POLICY).reason == 'question_version_mismatch'
    assert decide_v2(snapshot(), None, POLICY).reason == 'judge_unavailable'


@pytest.mark.parametrize('value', [None, True, float('nan'), -1, 2])
def test_v2_requires_a_valid_unfinished_signal(value):
    with pytest.raises(ValueError):
        v2_score(unfinished=value)


def test_clear_continuation_relation_is_preserved():
    s = replace(snapshot(), segments=(TranscriptSegment('a', 0, 1, 'I arrived'),
        TranscriptSegment('b', 3, 4, 'at the station.')))
    result = decide_v2(s, v2_score(relation='continuation', relation_probabilities=(.95, .03, .02)), POLICY)
    assert result.action == 'yield' and result.relation == 'continuation'
    assert result.snapshot_key == s.key and s.text == 'I arrived at the station.'


def test_clear_help_with_no_unfinished_content_does_not_require_high_handoff():
    # Observed diagnostic scores: the request is clear but generic handoff lags.
    result = decide_v2(snapshot('没电那个词怎么说来着？'),
        v2_score(complete=.47, yielding=.42, help=.88, hold=.10, unfinished=.08), POLICY)
    assert result.action == 'help'


def test_partial_help_signal_cannot_override_an_unfinished_thought():
    result = decide_v2(snapshot(), v2_score(help=.88, yielding=.42, unfinished=.9), POLICY)
    assert result.action == 'uncertain'


def test_question_which_is_itself_cut_off_never_bypasses_unfinished_guard():
    result = decide_v2(snapshot('Could you explain why the'),
        v2_score(complete=.1, yielding=.95, help=.95, unfinished=.95), POLICY)
    assert result.action == 'uncertain' and result.reason == 'conflicting_unfinished_help'
