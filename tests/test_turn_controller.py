import pytest

from app.tutor.turn_controller import TurnController
from app.tutor.turn_intent import IntentPolicy, JudgeScores, decide


POLICY = IntentPolicy(high=.85, low=.2, version='fixture')


def finish(c, item='a', text='Why for?', start=0, stop=1):
    c.on_speech_start(item, start)
    c.on_speech_stop(item, stop)
    return c.on_transcript(item, text)


def answer(s, action='yield'):
    values = {'yield': (.99, .99, .01, .01), 'continue': (.1, .1, .01, .01),
              'hold': (.2, .1, .99, .01), 'help': (.2, .99, .01, .99)}[action]
    relation = {} if len(s.segments) == 1 else dict(relation='continuation', relation_probabilities=(.99, .005, .005))
    return decide(s, JudgeScores(*values, model='jev-1.13.0', **relation), POLICY)


def test_one_reply_commit_and_duplicate_events_are_idempotent():
    c = TurnController('u')
    actions = finish(c)
    s = actions[-1].snapshot
    assert actions[-1].kind == 'judge'
    assert c.on_transcript('a', 'Why for?') == ()
    assert c.on_decision(answer(s))[-1].kind == 'prepare'
    assert c.try_commit(s.key)[0].kind == 'commit'
    assert c.try_commit(s.key) == ()
    assert c.on_decision(answer(s)) == ()


@pytest.mark.parametrize('pause', [.5, 2, 4, 8, 90])
def test_continuation_has_no_fixed_expiry(pause):
    c = TurnController('u')
    s = finish(c, text='Many people were enjoying')[-1].snapshot
    c.on_decision(answer(s, 'continue'))
    s2 = finish(c, 'b', 'the fresh air.', 1 + pause, 2 + pause)[-1].snapshot
    assert s2.utterance_id == s.utterance_id and s2.revision > s.revision
    assert s2.text == 'Many people were enjoying the fresh air.'
    assert c.on_decision(answer(s2))[-1].kind == 'prepare'


def test_inflight_old_result_is_dropped_and_latest_snapshot_dispatched_once():
    c = TurnController('u')
    old = finish(c)[-1].snapshot
    assert finish(c, 'b', 'And why?', 3, 4)[-1].kind == 'preview'
    actions = c.on_decision(answer(old))
    assert [a.kind for a in actions] == ['judge']
    current = actions[0].snapshot
    assert current.text == 'Why for? And why?'
    assert c.on_decision(answer(old)) == ()  # Must not release new owner.
    assert c.on_decision(answer(current))[-1].kind == 'prepare'


def test_speech_start_revokes_prepared_answer_before_asr():
    c = TurnController('u')
    s = finish(c)[-1].snapshot
    c.on_decision(answer(s))
    assert c.on_speech_start('b', 2)[0].kind == 'invalidate'
    assert c.try_commit(s.key) == ()


def test_out_of_order_asr_waits_for_all_and_keeps_original_text():
    c = TurnController('u')
    c.on_speech_start('a', 0); c.on_speech_stop('a', 1)
    c.on_speech_start('b', 3); c.on_speech_stop('b', 4)
    assert [a.kind for a in c.on_transcript('b', 'the air')] == ['preview']
    s = c.on_transcript('a', 'enjoying')[-1].snapshot
    assert s.text == 'enjoying the air'


def test_idle_only_checks_once_never_auto_commits_and_hold_never_prompts():
    c = TurnController('u', check_in_after=6)
    assert c.on_idle(100) == ()
    s = finish(c)[-1].snapshot
    c.on_decision(answer(s, 'continue'))
    assert c.on_idle(6) == ()
    assert c.on_idle(7)[0].kind == 'check_in'
    assert c.on_idle(99) == ()
    assert c.try_commit(s.key) == ()
    d = TurnController('v', check_in_after=6)
    s = finish(d, text='让我想想')[-1].snapshot
    d.on_decision(answer(s, 'hold'))
    assert d.on_idle(1000) == ()
    s2 = finish(d, 'b', '告诉我吧', 1001, 1002)[-1].snapshot
    assert d.on_decision(answer(s2, 'help'))[-1].kind == 'prepare'


def test_timeout_late_result_disconnect_and_segment_limit():
    c = TurnController('u')
    s = finish(c)[-1].snapshot
    assert c.on_judge_failure(s.key, 'timeout')[-1].kind == 'wait'
    assert c.on_decision(answer(s)) == ()
    assert c.close()[0].snapshot.text == 'Why for?'
    assert c.close() == () and c.on_speech_start('b', 4) == ()
    c = TurnController('v', max_segments=1)
    finish(c)
    assert c.on_speech_start('b', 2)[-1].kind == 'incomplete'
    assert c.snapshot.text == 'Why for?'


def test_committed_turn_cannot_be_rewritten_and_stale_decision_from_other_turn_ignored():
    c = TurnController('u')
    s = finish(c)[-1].snapshot
    d = TurnController('other')
    other = finish(d)[-1].snapshot
    assert c.on_decision(answer(other)) == ()
    c.on_decision(answer(s)); c.try_commit(s.key)
    assert c.on_transcript('a', 'changed') == ()
    assert c.on_speech_start('b', 2)[0].kind == 'new_turn'
    assert c.snapshot.text == 'Why for?'


def test_asr_before_stop_and_duplicate_start_stop_do_not_lose_words():
    c = TurnController('u')
    c.on_speech_start('a', 0)
    assert c.on_speech_start('a', 0) == ()
    assert [a.kind for a in c.on_transcript('a', 'No.')] == ['preview']
    s = c.on_speech_stop('a', 1)[0].snapshot
    assert s.text == 'No.'
    assert c.on_speech_stop('a', 1) == ()


def test_transcript_replacement_invalidates_old_judgment_and_failed_asr_preserves_draft():
    c = TurnController('u')
    s = finish(c)[-1].snapshot
    c.on_transcript('a', 'Why wait for me?')
    updated = c.on_decision(answer(s))[0].snapshot
    assert updated.text == 'Why wait for me?'
    assert c.try_commit(s.key) == ()
    c.on_speech_start('b', 2); c.on_speech_stop('b', 3)
    a = c.on_transcript_failure('b')[0]
    assert a.kind == 'incomplete' and a.snapshot.text == 'Why wait for me?'
    assert c.on_decision(answer(updated)) == ()


@pytest.mark.parametrize('text,stop', [('x' * 8001, 1), ('some speech', 121)])
def test_resource_limits_never_become_normal_commit(text, stop):
    c = TurnController('u')
    actions = c.on_speech_start('a', 0) + c.on_speech_stop('a', stop) + c.on_transcript('a', text)
    assert c.state == 'incomplete'
    assert any(a.kind == 'incomplete' for a in actions)
    assert not any(a.kind in ('judge', 'prepare', 'commit') for a in actions)


def test_generation_watchdog_uses_progress_not_total_duration():
    now = [10.0]
    c = TurnController('u', clock=lambda: now[0])
    s = finish(c)[-1].snapshot
    c.on_decision(answer(s))
    assert c.on_idle(18)[0].kind == 'slow'
    now[0] = 20
    c.on_generation_progress(s.key)
    assert c.on_idle(26) == ()
    assert [a.kind for a in c.on_idle(35)] == ['cancel_prepare', 'recoverable']
    assert c.try_commit(s.key) == ()
    assert c.snapshot.text == 'Why for?'
    assert finish(c, 'b', 'I meant this one', 36, 37)[-1].kind == 'judge'


def test_new_topic_is_explicit_action_metadata_not_silently_merged():
    c = TurnController('u')
    s = finish(c, text='I was going to')[-1].snapshot
    c.on_decision(answer(s, 'continue'))
    s = finish(c, 'b', 'Forget that. What does fresh mean?', 3, 4)[-1].snapshot
    decision = decide(s, JudgeScores(.99, .99, .01, .99, model='jev-1.13.0',
                       relation='new_topic_or_control', relation_probabilities=(.005, .005, .99)), POLICY)
    action = c.on_decision(decision)[0]
    assert action.relation == 'new_topic_or_control'
    assert len(action.snapshot.segments) == 2
    assert c.try_commit(s.key)[0].relation == 'new_topic_or_control'


def test_missing_empty_transcript_and_active_audio_limit_recover_without_reply():
    c = TurnController('missing')
    c.on_speech_start('a', 0); c.on_speech_stop('a', 1)
    assert c.on_idle(10) == ()
    assert c.on_idle(11)[0].reason == 'transcript_timeout'
    assert c.on_transcript('a', 'late') == ()
    empty = TurnController('empty')
    assert finish(empty, text='   ')[-1].reason == 'empty_transcript'
    active = TurnController('active')
    active.on_speech_start('a', 0)
    assert active.on_idle(121)[0].reason == 'resource_limit'
