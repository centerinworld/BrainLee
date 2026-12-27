from scripts.review.dryrun_cf_first_cfs_cumulative_20261030 import verdict, q1_check

def test_drift_is_held():
    assert verdict(100.0, 100.0)[:2] == ('held', 'DRIFT')

def test_q1_source_difference_but_value_match_passes():
    assert q1_check(123_456_789, 123_456_000) == (True, 'PASS')
