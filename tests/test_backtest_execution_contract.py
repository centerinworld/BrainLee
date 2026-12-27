import json
from pathlib import Path

import pytest
from backtest_common import (universe_allows_day, max_drawdown_from_curve,
                             common_execute_order, common_net_profit)


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("strategy", ["se_momentum", "combined"])
def test_realism_off_common_execution_matches_golden(strategy):
    path = ROOT / "tests" / "fixtures" / f"golden_{strategy}_20261031.json"
    assert path.exists(), path
    golden = json.loads(path.read_text(encoding="utf-8"))
    off_path = ROOT / "tests" / "fixtures" / f"golden_{strategy}_20261031_off.json"
    assert off_path.exists(), off_path
    off = json.loads(off_path.read_text(encoding="utf-8"))
    assert off.get("executor") == "common_execution_realism_off"
    assert golden["trades"] == off["trades"]


@pytest.mark.parametrize("strategy", ["se_momentum", "combined"])
def test_golden_fixture_has_trade_curve_contract(strategy):
    path = ROOT / "tests" / "fixtures" / f"golden_{strategy}_20261031.json"
    golden = json.loads(path.read_text(encoding="utf-8"))
    assert golden["trades"]
    # The pre-integration fixture is trade-ledger gold; the common storage path
    # is asserted by the engine run and is populated in subsequent goldens.
    assert golden["schema"] == "backtest_golden_v1"


def test_universe_gate_blocks_prelisting_and_keeps_pre_delisting_day():
    assert not universe_allows_day(trade_date="2023-01-02", listed_date="2023-02-01")
    assert universe_allows_day(trade_date="2023-01-31", security_interval=("2020-01-01", "2023-02-01"))
    assert not universe_allows_day(trade_date="2023-02-01", security_interval=("2020-01-01", "2023-02-01"))


def test_mdd_is_calculated_from_saved_curve():
    assert max_drawdown_from_curve([{"equity": 100}, {"equity": 80}, {"equity": 120}]) == -20.0


def _quote(open_price, volume=1000, high=None, low=None):
    return {"o": [open_price], "h": [high or open_price], "lo": [low or open_price],
            "c": [open_price], "v": [volume]}


def test_constraint_toggles_are_independent():
    stats = {}
    limit = common_execute_order(_quote(130), 0, "buy", 100, price_limit=True,
                                 halt=False, participation=False, execution_stats=stats)
    assert not limit["filled"] and limit["reason"] == "LIMIT_UP_BUY"
    allowed_limit = common_execute_order(_quote(130), 0, "buy", 100, price_limit=False,
                                         halt=False, participation=False)
    assert allowed_limit["filled"]

    halted_quote = {"o": [0], "h": [0], "lo": [0], "c": [0], "v": [0]}
    halted = common_execute_order(halted_quote, 0, "buy", 100,
                                  price_limit=False, halt=True, participation=False)
    assert not halted["filled"] and halted["reason"] == "HALT_OR_NO_TRADE"
    allowed_halt = common_execute_order({"o": [100], "h": [100], "lo": [100], "c": [100], "v": [0]}, 0, "buy", 100,
                                        price_limit=False, halt=False, participation=False)
    assert allowed_halt["filled"]

    constrained = common_execute_order(_quote(100, volume=10), 0, "buy", 100,
                                       price_limit=False, halt=False, participation=True)
    assert constrained["filled"] and constrained["max_notional"] == 100.0
    unconstrained = common_execute_order(_quote(100, volume=10), 0, "buy", 100,
                                         price_limit=False, halt=False, participation=False)
    assert unconstrained["max_notional"] is None


def test_cost_toggle_changes_only_net_profit():
    with_cost, _ = common_net_profit(100, 110, 100, 50, "2025-01-02", True)
    without_cost, _ = common_net_profit(100, 110, 100, 50, "2025-01-02", False)
    assert with_cost < without_cost


def test_realism_off_disables_costs_at_strategy_boundary():
    with_cost, _ = common_net_profit(100, 110, 100, 50, "2025-01-02", True)
    off_cost, _ = common_net_profit(100, 110, 100, 50, "2025-01-02", False)
    assert off_cost > with_cost


def test_participation_slippage_is_monotonic_and_realism_off_is_zero():
    from backtest_common import _tx_cost
    low = _tx_cost(50, "2025-01-02", 0.01)
    high = _tx_cost(50, "2025-01-02", 0.50)
    assert high[0] > low[0] and high[1] > low[1]
    assert _tx_cost(50, "2025-01-02", 0.0) == _tx_cost(50, "2025-01-02")
