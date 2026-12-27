from scripts.review.restore_dep_unit_20261206 import neighbours_agree, scale_of


def test_scale_requires_one_exact_power():
    assert scale_of(9527498175000000.0, [9527498175.0]) == 6
    assert scale_of(5000.0, [5_000_000.0]) == -3
    assert scale_of(5000.0, [5_100_000.0]) is None
    assert scale_of(5_000_000.0, [5000.0, 5.0]) is None


def test_other_years_must_support_the_new_value_only():
    others = [10e9, 11e9, 16e9]
    assert neighbours_agree(9.5e15, 9.5e9, others)
    assert not neighbours_agree(9.5e9, 9.5e6, others)  # current value already fits
    assert not neighbours_agree(9.5e15, 9.5e9, [])
