import pytest
from scripts.review.capex_candidate_guards import validate_capex_candidate
def test_negative_capex_rejected():
 with pytest.raises(AssertionError,match='capex_after_negative'): validate_capex_candidate(None,-1,0)
def test_krw_tolerance_enforced():
 with pytest.raises(AssertionError,match='capex_fnguide_tolerance'): validate_capex_candidate(None,1_000_000,3_500_000)
def test_moves_away_rejected():
 with pytest.raises(AssertionError,match='capex_moves_away'): validate_capex_candidate(90,100,0)
def test_valid_null_fill(): assert validate_capex_candidate(None,100,101)
