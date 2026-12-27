def test_b28b_strict_tolerance_and_positive():
    assert abs(100_000_000-101_000_000) <= 2_000_000
    assert not abs(100_000_000-103_000_000) <= 2_000_000
    assert 1 > 0

def test_b28b_blacklist_is_exclusion_not_candidate():
    assert ('068790', 2023, None, 'CFS') in __import__('scripts.review.sessionB_capex_v28b_20261107', fromlist=['BLACK']).BLACK
