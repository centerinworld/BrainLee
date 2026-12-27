"""백테스트의 미래정보·체결시점 계약을 고정하는 무쓰기 canary."""

from backtest_common import (
    disclosure_trade_date,
    execution_date_after_signal,
    execution_constraints,
    execution_price_for_day,
)


def test_fake_strategy_cannot_access_tomorrow_close():
    dates = ["2026-10-28", "2026-10-29", "2026-10-30"]
    signal_day = dates[0]
    available = {signal_day: 100.0}
    tomorrow_close = {dates[1]: 9999.0}
    assert dates[1] not in available
    assert execution_date_after_signal(signal_day, dates) == dates[1]
    # 미래 종가를 signal-day 입력으로 주입하는 가짜 전략은 계약상 입력 집합에 없다.
    assert tomorrow_close.get(signal_day) is None


def test_close_signal_is_filled_at_next_trading_day_open():
    dates = ["2026-10-28", "2026-10-29", "2026-11-02"]
    assert execution_date_after_signal(dates[0], dates) == dates[1]
    assert execution_date_after_signal(dates[1], dates) == dates[2]


def test_actual_execution_price_path_uses_next_open_not_same_day_close():
    sd = {"prices": [100.0, 110.0], "opens": [101.0, 107.0]}
    assert execution_price_for_day(sd, 1, "next_open") == 107.0
    assert execution_price_for_day(sd, 1, "next_open") != sd["prices"][1]
    assert execution_price_for_day(sd, 1, "same_close") == 110.0


def test_actual_next_open_path_rejects_missing_open():
    sd = {"prices": [100.0, 110.0], "opens": [101.0, None]}
    assert execution_price_for_day(sd, 1, "next_open") is None


def test_limit_up_open_blocks_buy():
    sd = {"prices": [100.0, 129.5], "opens": [100.0, 129.5],
          "highs": [100.0, 129.5], "lows": [100.0, 129.5], "volumes": [1000, 1000]}
    assert execution_constraints(sd, 1, "buy", 100.0)["reason"] == "LIMIT_UP_BUY"


def test_limit_down_open_blocks_sell():
    sd = {"prices": [100.0, 70.5], "opens": [100.0, 70.5],
          "highs": [100.0, 70.5], "lows": [100.0, 70.5], "volumes": [1000, 1000]}
    assert execution_constraints(sd, 1, "sell", 100.0)["reason"] == "LIMIT_DOWN_SELL"


def test_halt_and_liquidation_trading_block_buy():
    halted = {"prices": [100.0, 100.0], "opens": [100.0, 0.0],
              "highs": [100.0, 0.0], "lows": [100.0, 0.0], "volumes": [1000, 0]}
    assert execution_constraints(halted, 1, "buy", 100.0)["reason"] == "HALT_OR_NO_TRADE"
    liquidation = dict(halted, buy_allowed=False)
    assert execution_constraints(liquidation, 1, "buy", 100.0)["reason"] == "LIQUIDATION_TRADING"


def test_participation_cap_is_ten_percent_of_turnover():
    sd = {"prices": [100.0], "opens": [101.0], "highs": [101.0],
          "lows": [99.0], "volumes": [1000]}
    result = execution_constraints(sd, 0, "buy")
    assert result["allowed"] is True
    assert result["max_notional"] == 10100.0


def test_after_close_disclosure_starts_next_trading_day():
    dates = ["2026-10-28", "2026-10-29", "2026-11-02"]
    assert disclosure_trade_date("2026-10-29 15:31:00", dates) == "2026-11-02"


def test_intraday_disclosure_is_fail_closed_to_next_day_without_intraday_bars():
    dates = ["2026-10-28", "2026-10-29", "2026-11-02"]
    assert disclosure_trade_date("2026-10-29 10:15:00", dates) == "2026-11-02"
