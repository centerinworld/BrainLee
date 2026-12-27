from scripts.review.sessionB_capex_v23_20261106 import candidate_exclusion

def test_b23_exclusion_rules():
    assert candidate_exclusion(None, -1, "KRW", ["r"]) == "negative_q_from_diff"
    assert candidate_exclusion(10, 0, "KRW", ["r"]) == "zero_after"
    assert candidate_exclusion(10, -10, "KRW", ["r"]) == "sign_flip"
    assert candidate_exclusion(1, 101, "KRW", ["r"]) == "magnitude_unexplained"
    assert candidate_exclusion(100, 0.9, "KRW", ["r"]) == "magnitude_unexplained"
    assert candidate_exclusion(10, 10, "USD", ["r"]) == "currency_unverified"
    assert candidate_exclusion(10, 10, "KRW", [None]) == "rcept_missing"
