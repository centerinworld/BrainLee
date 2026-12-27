from scripts.review.audit_q3_c13_reaudit_20261027 import multiplier_match


def test_q3_account_value_is_not_misclassified_as_match():
    # 001740/2017 Q3 operating profit: DB had 97, DART had 52,805.
    assert multiplier_match(97, 52805)["status"] == "MISMATCH"


def test_unit_scale_is_explicit():
    result = multiplier_match(12_000_000, 12)
    assert result["status"] == "UNIT_SCALE"
    assert result["multiplier"] == 1_000_000


def test_two_million_tolerance_is_inclusive():
    assert multiplier_match(102_000_000, 100_000_000)["status"] == "MATCH"
