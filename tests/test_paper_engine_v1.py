from __future__ import annotations

import pytest

from paper_engine import (
    FutureDataAccessError,
    GoldenCrossConfig,
    config_fingerprint,
    execution_costs,
    verify_signal_input,
    reconstruct_positions,
)


def test_config_fingerprint_is_deterministic_and_changes_with_parameters():
    assert config_fingerprint(GoldenCrossConfig()) == config_fingerprint(GoldenCrossConfig())
    assert config_fingerprint(GoldenCrossConfig(stop=-0.10)) != config_fingerprint(GoldenCrossConfig())


def test_future_data_is_rejected():
    with pytest.raises(FutureDataAccessError):
        verify_signal_input([{"date": "2026-10-25", "stock_code": "005930"}], "2026-10-24")


def test_same_signal_set_has_same_fingerprint():
    rows = [{"date": "2026-10-24", "stock_code": "005930", "side": "BUY", "score": 1.2}]
    assert verify_signal_input(rows, "2026-10-24") == verify_signal_input(rows, "2026-10-24")


def test_cost_model_matches_backtest_rates_for_large_cap_sell():
    costs = execution_costs(10_000, 1_000_000, "SELL")
    assert costs["fee"] == pytest.approx(150.0)
    assert costs["tax"] == pytest.approx(1800.0)
    assert costs["slippage"] == pytest.approx(1000.0)


def test_rebuy_starts_a_new_lot_after_full_sell():
    fills = [
        {"fill_id": 1, "stock_code": "000001", "side": "BUY", "execute_date": "2026-01-02", "quantity": 10, "open_price": 100},
        {"fill_id": 2, "stock_code": "000001", "side": "SELL", "execute_date": "2026-01-03", "quantity": 10, "open_price": 90},
        {"fill_id": 3, "stock_code": "000001", "side": "BUY", "execute_date": "2026-01-04", "quantity": 5, "open_price": 200},
    ]
    out = reconstruct_positions(fills, "2026-01-04")
    assert out["000001"]["quantity"] == 5
    assert out["000001"]["entry_date"] == "2026-01-04"
    assert out["000001"]["entry_price"] == 200


def test_reconstruct_rejects_sell_above_holdings():
    with pytest.raises(AssertionError):
        reconstruct_positions([{"fill_id": 1, "stock_code": "000001", "side": "SELL", "execute_date": "2026-01-03", "quantity": 1, "open_price": 90}], "2026-01-03")

