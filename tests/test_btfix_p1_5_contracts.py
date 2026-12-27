import pytest
import inspect

from btfix_p1_5 import (
    DEFAULT_CONTRACT,
    ExecutionContract,
    enforce,
    fill_order,
    krx_tick_size,
    reserved_buy_quantity,
    reserved_buy_amount,
    round_to_tick,
    settlement_due,
    slippage_rate,
)
from backtest_common import common_execute_order, common_net_profit


def bar(open_price=100, volume=100, **extra):
    return {"open": open_price, "high": open_price, "low": open_price,
            "close": open_price, "volume": volume, **extra}


def test_contract_is_mandatory_only_for_rebase_and_legacy_is_unchanged():
    assert enforce("legacy-run", None) is False
    assert enforce("rs_20261115_rebase_pilot", None) is True
    with pytest.raises(ValueError, match="rs_20261115_rebase"):
        enforce("legacy-run", True)
    with pytest.raises(ValueError, match="mandatory"):
        enforce("rs_20261115_rebase_pilot", False)


@pytest.mark.parametrize("price, tick", [(1999, 1), (2000, 5), (4999, 5),
                                           (5000, 10), (10000, 10),
                                           (50000, 100), (100000, 100),
                                           (500000, 1000)])
def test_krx_tick_table(price, tick):
    assert krx_tick_size(price) == tick


def test_tick_rounding_matches_live_paper_nearest_rule_and_historical_table():
    # Live/PAPER routes/kis_trading.py uses the unified 2023-01-25 table and
    # nearest rounding for both sides; the adapter must not invent side bias.
    assert round_to_tick(1234, "buy") == 1234
    assert round_to_tick(1234, "sell") == 1234
    assert round_to_tick(1237, "buy") == 1237
    assert round_to_tick(1237, "sell") == 1237
    assert krx_tick_size(1999) == 1
    assert krx_tick_size(2000) == 5
    assert krx_tick_size(1999, "2023-01-24") == 5
    assert krx_tick_size(2000, "2023-01-24") == 5
    assert krx_tick_size(1000, "2023-01-24") == 5


def test_limit_policy_is_date_sensitive_and_halt_is_unfillable():
    assert fill_order(bar(115, 100), day="2015-06-12", side="buy",
                      previous_close=100)["filled"] is False
    assert fill_order(bar(130, 100), day="2015-06-16", side="buy",
                      previous_close=100)["filled"] is False
    halted = fill_order(bar(0, 0, status="SUSPENDED"), day="2025-01-02", side="buy")
    assert halted["reason"] == "HALT_OR_NO_TRADE"


def test_partial_fill_and_participation_slippage_are_declared():
    result = fill_order(bar(100, 100), day="2025-01-02", side="buy",
                        requested_qty=20, mkt_cap_억=50)
    assert result["filled"] and result["quantity"] == 10
    assert result["partial"] is True
    assert result["participation_ratio"] == pytest.approx(0.10)
    assert result["slippage_rate"] > 0.008


def test_slippage_uses_actual_filled_quantity_not_the_cap():
    result = fill_order(bar(100, 10_000), day="2025-01-02", side="buy",
                        requested_qty=7, mkt_cap_억=50)
    assert result["max_quantity"] == 1_000
    assert result["quantity"] == 7
    assert result["participation_ratio"] == pytest.approx(7 / 10_000)
    assert result["volume"] == 10_000


def test_settlement_is_trading_day_based_and_buy_reserve_includes_actual_impact():
    assert not settlement_due(10, 11)
    assert settlement_due(10, 12)
    reserved = reserved_buy_amount(7, 100, 50, "2025-01-02", 7 / 10_000)
    assert reserved > 700


def test_buy_reserves_fee_and_slippage_before_sizing():
    assert reserved_buy_quantity(10_000, 100, 50, "2025-01-02") < 100


def test_common_executor_uses_contract_only_when_explicitly_enabled():
    q = {"o": [130], "c": [130], "h": [130], "lo": [130], "v": [100]}
    legacy = common_execute_order(q, 0, "buy", 100, price_limit=True,
                                  halt=True, participation=True)
    strict = common_execute_order(q, 0, "buy", 100, price_limit=True,
                                  halt=True, participation=True,
                                  execution_contract=True, trade_date="2025-01-02")
    assert legacy["filled"] is False and strict["filled"] is False
    assert strict["reason"] == "LIMIT_UP_BUY"


def test_contract_fingerprint_is_stable_and_declared():
    c = ExecutionContract()
    assert c.fingerprint() == DEFAULT_CONTRACT.fingerprint()
    assert c.payload()["contract_version"] == "btfix-p1-5-v1"


def test_engine_boundary_can_validate_raw_bar_then_return_adjusted_price():
    sd = {"o": [260], "c": [260], "v": [100]}
    order = common_execute_order(
        sd, 0, "buy", previous_close=200,
        execution_contract=True, trade_date="2025-01-02",
        raw_bar={"open": 130, "close": 130, "volume": 100},
        price_scale=2.0,
    )
    assert order["filled"] is True
    assert order["raw_price"] == 130
    assert order["price"] == 260
    assert order["max_quantity"] == 10


def test_entry_and_exit_participation_are_costed_separately():
    low_entry = common_net_profit(
        100, 110, 100000, 50, "2025-01-02",
        entry_participation_ratio=0.01,
        exit_participation_ratio=0.10,
    )[0]
    high_entry = common_net_profit(
        100, 110, 100000, 50, "2025-01-02",
        entry_participation_ratio=0.10,
        exit_participation_ratio=0.01,
    )[0]
    assert low_entry != high_entry


def test_strict_forced_exit_still_obeys_halt_and_limit_rules():
    halted = common_execute_order(
        {"o": [130], "c": [130], "v": [0]}, 0, "sell", previous_close=100,
        execution_contract=True, trade_date="2025-01-02",
    )
    limit_down = common_execute_order(
        {"o": [70], "c": [70], "v": [100]}, 0, "sell", previous_close=100,
        execution_contract=True, trade_date="2025-01-02",
    )
    assert halted["filled"] is False and halted["reason"] == "HALT_OR_NO_TRADE"
    assert limit_down["filled"] is False and limit_down["reason"] == "LIMIT_DOWN_SELL"


def test_signal_sell_uses_deferred_cash_and_exit_date_pit_cap():
    source = inspect.getsource(common_execute_order)
    assert "from btfix_p1_5 import DEFAULT_CONTRACT, fill_order" in source
    # The generic rebase sell path must enqueue proceeds; release occurs only
    # through settlement_due at the start of a later trading day.
    import backtest_common
    engine_source = inspect.getsource(backtest_common._run_generic_backtest)
    assert "_credit_sale(day, _cost_part + net_amt)" in engine_source
    assert "_exit_mc = (_pit_mc(sc, day, _raw_bar['open'])" in engine_source
    assert not settlement_due(10, 11)
    assert settlement_due(10, 12)
    assert slippage_rate(50, 0.01) > slippage_rate(10_000, 0.01)
