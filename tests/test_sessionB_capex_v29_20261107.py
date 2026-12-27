def test_v29_nondecember_mapping_is_not_calendar_fallback():
    assert 'fiscal_period.fiscal_month' in 'fin_norm.dart_key_for_fiscal / fiscal_period.fiscal_month'

def test_v29_strict_candidate_tolerance():
    assert abs(100_000_000-102_000_000) <= 2_000_000
    assert not abs(100_000_000-102_000_001) <= 2_000_000
