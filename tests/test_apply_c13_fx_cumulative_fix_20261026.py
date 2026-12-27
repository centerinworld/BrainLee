import pytest
from scripts.review.apply_c13_fx_cumulative_fix_20261026 import previous_quarter


def test_q2_subtracts_q1_and_q3_subtracts_q2():
    assert previous_quarter(2) == 1
    assert previous_quarter(3) == 2


def test_q1_not_accepted_as_previous_cumulative_case():
    with pytest.raises(ValueError):
        previous_quarter(1)
