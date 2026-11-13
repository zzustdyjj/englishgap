from scripts.benchmark_jev_live import CASES, summarize


def test_failures_are_reported_and_not_counted_as_correct_waits():
    rows = [
        dict(status='ok', expected='wait', behavior='wait', elapsed_ms=250, input_tokens=10),
        dict(status='timeout', expected='wait', behavior='wait', elapsed_ms=10000, input_tokens=None),
        dict(status='ok', expected='reply', behavior='wait', elapsed_ms=400, input_tokens=20),
        dict(status='ok', expected='ambiguous', behavior='wait', elapsed_ms=1600, input_tokens=30),
    ]
    result = summarize(rows)
    assert result['requests'] == 4 and result['successful'] == 3
    assert result['reference_scored'] == 2 and result['matches'] == 1
    assert result['missed_replies'] == 1 and result['early_replies'] == 0
    assert result['p50_ms'] == 400 and result['p95_ms_nearest_rank'] == 1600
    assert result['successful_above_1500ms'] == 1 and result['input_tokens'] == 60


def test_dataset_reference_counts_and_unique_cases():
    assert len(CASES) == len({c[0] for c in CASES}) == 32
    assert sum(c[4] == 'reply' for c in CASES) == 18
    assert sum(c[4] == 'wait' for c in CASES) == 11
    assert sum(c[4] == 'ambiguous' for c in CASES) == 3
