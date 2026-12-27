from scripts.review.session1_factor_direction_dryrun_20261109 import backward_factor


def test_merge_direction():
    assert backward_factor(10, 1, "stock_merge_or_reduction") == 10.0


def test_split_direction():
    assert backward_factor(1, 10, "stock_split") == 0.1


def test_bonus_direction():
    assert backward_factor(1, 2, "bonus_issue") == 0.5


def test_capital_reduction_direction():
    assert backward_factor(10, 1, "capital_reduction") == 10.0
