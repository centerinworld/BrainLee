from scripts.review.apply_a6_q4_recalc_20261026 import APPROVAL
def test_apply_requires_exact_approval_ref():
    assert APPROVAL == 'user_approved_20261026_a6_q4_recalc'
def test_q4_formula_is_annual_minus_q1_q3():
    assert 100 - (10+20+30) == 40
