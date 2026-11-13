import importlib


def module():
    return importlib.import_module('scripts.compare_jev_policies')


def row(ident, variant, expected, behavior, status='ok', dataset='validation'):
    return dict(id=ident, variant=variant, round=1, expected=expected,
                behavior=behavior, status=status, dataset=dataset,
                elapsed_ms=250, input_tokens=10)


def test_comparison_separates_failures_ambiguity_and_error_denominators():
    rows = [row('a', 'v2', 'wait', 'reply'), row('b', 'v2', 'wait', 'wait'),
            row('c', 'v2', 'reply', 'wait'), row('d', 'v2', 'reply', 'reply'),
            row('e', 'v2', 'reply', 'wait', 'timeout'),
            row('f', 'v2', 'ambiguous', 'reply')]
    result = module().metrics(rows)
    assert result['requests'] == 6 and result['failures'] == 1
    assert result['wait_successful'] == 2 and result['early_replies'] == 1
    assert result['reply_successful'] == 2 and result['missed_replies'] == 1
    assert result['reply_total'] == 3 and result['reply_without_valid_response'] == 2
    assert result['ambiguous_total'] == 1 and result['ambiguous_replies'] == 1


def test_pairing_matches_round_dataset_and_id_and_reports_failed_pairs():
    rows = [row('a', 'v1', 'reply', 'wait'), row('a', 'v2', 'reply', 'reply'),
            row('b', 'v1', 'wait', 'wait'), row('b', 'v2', 'wait', 'reply'),
            row('c', 'v1', 'reply', 'reply'), row('c', 'v2', 'reply', 'wait', 'timeout'),
            row('a', 'v2', 'reply', 'reply', dataset='dev')]
    result = module().paired(rows)
    assert result['successful_pairs'] == 2 and result['failed_pairs'] == 1
    assert result['unpaired'] == 1
    assert result['improved'] == ['validation/1/a']
    assert result['regressed'] == ['validation/1/b']


def test_evaluation_sets_are_disjoint_and_requests_are_bounded():
    m = module()
    from scripts.benchmark_jev_live import CASES
    from scripts.jev_validation_cases import VALIDATION_CASES
    assert len(VALIDATION_CASES) >= 24
    assert len({c[0] for c in VALIDATION_CASES}) == len(VALIDATION_CASES)
    assert not ({c[0] for c in CASES} & {c[0] for c in VALIDATION_CASES})
    assert not ({tuple(c[3]) for c in CASES} & {tuple(c[3]) for c in VALIDATION_CASES})
    import pytest
    with pytest.raises(ValueError):
        m.validate_run(CASES, ['v1', 'v2'], 3, 160)
    assert m.validate_run(VALIDATION_CASES, ['v1', 'v2'], 1, 160) == 2 * len(VALIDATION_CASES)
