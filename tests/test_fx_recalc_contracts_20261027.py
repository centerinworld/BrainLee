from scripts.review.apply_fx_cashflow_recalc_20261026 import candidate_state


def test_drift_stops_before_apply():
    assert candidate_state(130_000_000, 100, 200) == "DRIFT"


def test_reexecution_is_zero_change():
    assert candidate_state(200, 100, 200) == "ALREADY_APPLIED"


def test_raw_currency_candidate_is_not_ready_without_expected_value():
    assert candidate_state(100, None, 200_000_000) == "DRIFT"
