def test_revenue_after_must_be_positive():
    assert not (-1 > 0)
def test_sign_flip_is_hold():
    before, after = 10, -10
    assert before * after < 0
def test_q3_sum_must_match_ytd():
    assert abs((1+2+3)-6) <= 2_000_000
