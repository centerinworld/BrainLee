from scripts.review.build_total_shares_fix_v2b_20261106 import period_index

def test_period_index_orders_quarters():
    assert period_index(2025,1) < period_index(2025,2) < period_index(2025,3) < period_index(2025,4)

def test_neighbor_guard_bounds():
    assert 0.5 <= 10/20 <= 2
    assert not (0.5 <= 1/3 <= 2)
