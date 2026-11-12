import pytest


def test_unverified_semantic_candidate_never_changes_default_or_profile():
    from app.tutor.endpointing import choose_endpoint_policy
    profile={'level':'beginner','hesitation_count':20}
    policy=choose_endpoint_policy(profile,{'semantic_vad':True})
    assert policy.provider_config()=={'type':'server_vad','threshold':.5,'silence_duration_ms':800}
    assert profile=={'level':'beginner','hesitation_count':20}
    assert not policy.prompt_on_stall
    assert policy.max_wait_ms==65000


def test_candidate_requires_measured_approval_and_has_finite_bounds():
    from app.tutor.endpointing import choose_endpoint_policy, EndpointPolicy
    assert choose_endpoint_policy({}, {'semantic_vad':True,'semantic_validated':True}).mode=='semantic_candidate'
    with pytest.raises(ValueError):EndpointPolicy(max_wait_ms=0)
    with pytest.raises(ValueError):EndpointPolicy(base_silence_ms=50000)


def test_benchmark_summary_counts_failures_and_reports_tail():
    from app.tutor.endpointing import summarize_trials
    result=summarize_trials([
        {'response_start_ms':900,'speech_end_truth_ms':1000,'responses':2,'expects_speech':True},
        {'response_start_ms':1800,'speech_end_truth_ms':1000,'responses':1,'expects_speech':True},
        {'response_start_ms':2200,'speech_end_truth_ms':1000,'responses':1,'expects_speech':True},
        {'response_start_ms':None,'responses':0,'expects_speech':True},
        {'response_start_ms':800,'responses':1,'expects_speech':False}])
    assert result['early']==1 and result['missed']==1 and result['false_trigger']==1 and result['duplicate']==1
    assert result['latency_p50_ms']==1000 and result['latency_p95_ms']==1200


@pytest.mark.parametrize('text', ['I would like to.', 'Yesterday I, um...', '我想说的是……', '因为', '嗯……'])
def test_obvious_hesitation_gets_a_bounded_extra_window(text):
    from app.tutor.endpointing import continuation_wait_ms
    assert 1000 <= continuation_wait_ms(text) <= 1400


@pytest.mark.parametrize('text', ['Yes.', 'No', 'OK', 'I went home.', 'Yesterday I go school.',
    'I do not know.', '我不知道', '慢放两遍', 'How do you pronounce to?', 'to', ''])
def test_complete_short_or_imperfect_utterances_are_not_held(text):
    from app.tutor.endpointing import continuation_wait_ms
    assert continuation_wait_ms(text) == 0
