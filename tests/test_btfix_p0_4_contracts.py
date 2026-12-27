from __future__ import annotations

import pytest

from btfix_p0_4 import (
    BenchmarkCoverageError,
    CostModel,
    _costed_index,
    _calendar_from_curve,
    _random_null_series,
    _tracking_metrics,
    equal_weight_series,
    enforce_run_set,
    load_index_series,
    load_pit_universe_prices,
    series_metrics,
)


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _Conn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=()):
        return _Result(self.rows)


def test_run_set_boundary_and_calendar_are_fail_closed():
    enforce_run_set("rs_20261115_rebase_pilot")
    with pytest.raises(ValueError):
        enforce_run_set("legacy")
    curve = [{"date": "2024-06-03", "equity": 100}, {"date": "2024-06-04", "equity": 101}]
    assert _calendar_from_curve(curve) == ["2024-06-03", "2024-06-04"]
    with pytest.raises(BenchmarkCoverageError):
        _calendar_from_curve([{"date": "2024-06-04", "equity": 101}, {"date": "2024-06-03", "equity": 100}])


def test_index_loader_rejects_a_gap_in_the_strategy_calendar():
    conn = _Conn([("2024-06-03", 2600.0)])
    with pytest.raises(BenchmarkCoverageError, match="gap"):
        load_index_series(conn, "KOSPI", ["2024-06-03", "2024-06-04"])


def test_index_loader_labels_price_only_basis_and_preserves_calendar():
    conn = _Conn([("2024-06-03", 2600.0), ("2024-06-04", 2610.0)])
    out = load_index_series(conn, "KOSPI", ["2024-06-03", "2024-06-04"])
    assert out["basis"] == "price_index_only"
    assert out["total_return_like"] is False
    assert out["coverage"] == {"expected": 2, "observed": 2, "missing": []}


def test_metrics_and_active_return_are_deterministic():
    strategy = [100.0, 110.0, 105.0]
    benchmark = [100.0, 104.0, 106.0]
    metrics = series_metrics(strategy, periods_per_year=2)
    assert metrics["total_return"] == pytest.approx(0.05)
    comparison = _tracking_metrics(strategy, benchmark, periods_per_year=2)
    assert comparison["excess_total_return"] == pytest.approx(-0.01)
    assert len(comparison["excess_returns"]) == 2


def test_cost_model_matches_runtime_fee_and_year_tax_contract():
    costs = CostModel()
    assert costs.buy_rate() == pytest.approx(0.00015)
    assert costs.sell_rate("2024-05-30") == pytest.approx(0.00195)


def test_equal_weight_uses_only_date_effective_pit_names_and_price_drift_turnover():
    days = ["2024-01-02", "2024-01-03"]
    prices = {
        days[0]: {"A": 100.0, "B": 100.0, "NONPIT": 1.0},
        days[1]: {"A": 110.0, "B": 100.0, "NONPIT": 1000.0},
    }
    universe = {days[0]: {"A", "B"}, days[1]: {"A", "B"}}
    no_cost = CostModel(fee_rate=0.0, sell_tax_by_year={2024: 0.0})
    out = equal_weight_series(prices, {day: 2 for day in days}, days, 100.0, no_cost, universe)
    assert out[-1] == pytest.approx(105.0)

    with_fee = CostModel(fee_rate=0.10, sell_tax_by_year={2024: 0.0})
    costed = equal_weight_series(prices, {day: 2 for day in days}, days, 100.0, with_fee, universe)
    assert costed[-1] < out[-1]


def test_equal_weight_rebalance_charges_sell_tax_on_one_way_turnover():
    days = ["2024-01-02", "2024-01-03"]
    prices = {days[0]: {"A": 100.0, "B": 100.0}, days[1]: {"A": 110.0, "B": 100.0}}
    costs = CostModel(fee_rate=0.0, sell_tax_by_year={2024: 0.10})
    out = equal_weight_series(prices, {day: 2 for day in days}, days, 100.0, costs,
                              {day: {"A", "B"} for day in days})
    # Gross = 1.05; drifted A weight = 110/210, so one-way turnover is
    # |1/2 - 110/210| = 1/42.  Tax is charged on that sell-side notional and
    # again on terminal liquidation.
    expected = 100.0 * 1.05 * (1.0 - 0.10 / 42.0) * (1.0 - 0.10)
    assert out[-1] == pytest.approx(expected)


def test_equal_weight_return_starts_from_pre_entry_cash_like_index():
    days = ["2024-01-02", "2024-01-03"]
    prices = {days[0]: {"A": 100.0}, days[1]: {"A": 110.0}}
    universe = {day: {"A"} for day in days}
    costs = CostModel(fee_rate=0.10, sell_tax_by_year={2024: 0.0})

    equal_weight = equal_weight_series(prices, {day: 1 for day in days}, days,
                                       100.0, costs, universe)
    index_style = _costed_index([100.0, 110.0], days, 100.0, costs)

    # Buy at 10% cost, gain 10%, then liquidate at 10% cost: 89.1, or -10.9%
    # from the original 100 cash. Measuring equal-weight from its old
    # post-entry starting point incorrectly reported -1.0%.
    assert equal_weight[0] == pytest.approx(100.0)
    assert series_metrics(equal_weight)["total_return"] == pytest.approx(-0.109)
    assert series_metrics(equal_weight)["total_return"] == pytest.approx(
        series_metrics(index_style)["total_return"]
    )


def test_prior_pit_names_need_the_next_close_before_transition():
    class TransitionConn:
        def __init__(self):
            self.calls = 0

        def execute(self, sql, params=()):
            self.calls += 1
            if self.calls == 1:
                return _Result([("A",)])
            if self.calls == 2:
                return _Result([("B",)])
            return _Result([("A", "2024-01-02", 100.0), ("B", "2024-01-03", 100.0)])

    with pytest.raises(BenchmarkCoverageError, match="prior-universe next-close"):
        load_pit_universe_prices(TransitionConn(), ["2024-01-02", "2024-01-03"])


def test_random_null_enters_at_close_and_excludes_pre_entry_return():
    days = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05"]
    prices = {day: {"A": value} for day, value in zip(days, [100.0, 200.0, 200.0, 200.0])}
    trades = [{"entry_date": days[2], "exit_date": days[3]}]
    no_cost = CostModel(fee_rate=0.0, sell_tax_by_year={2024: 0.0})
    out = _random_null_series(prices, days, trades, 100.0, no_cost, seed=7)
    assert out[-1] == pytest.approx(100.0)

    first_day_trade = [{"entry_date": days[0], "exit_date": days[1]}]
    first_day = _random_null_series(prices, days, first_day_trade, 100.0, no_cost, seed=7)
    assert first_day[-1] == pytest.approx(200.0)


def test_random_null_accepts_same_day_trade_and_charges_round_trip_cost():
    days = ["2024-01-02", "2024-01-03"]
    prices = {day: {"A": 100.0} for day in days}
    costs = CostModel(fee_rate=0.01, sell_tax_by_year={2024: 0.02})
    out = _random_null_series(prices, days,
                              [{"entry_date": days[0], "exit_date": days[0]}],
                              100.0, costs, seed=7)
    assert out[-1] == pytest.approx(100.0 * (1.0 - 0.01 - 0.03))


def test_random_null_fails_closed_on_active_holding_price_gap():
    days = ["2024-01-02", "2024-01-03", "2024-01-04"]
    prices = {days[0]: {"A": 100.0}, days[1]: {}, days[2]: {"A": 100.0}}
    with pytest.raises(BenchmarkCoverageError, match="holding price gap"):
        _random_null_series(prices, days,
                            [{"entry_date": days[0], "exit_date": days[2]}],
                            100.0, CostModel(fee_rate=0.0, sell_tax_by_year={2024: 0.0}),
                            seed=7)


def test_information_ratio_uses_annualized_daily_excess_ratio():
    comparison = _tracking_metrics([100.0, 101.0, 103.0], [100.0, 100.0, 100.0], periods_per_year=4)
    excess = [0.01, 103.0 / 101.0 - 1.0]
    mean = sum(excess) / len(excess)
    sd = (sum((x - mean) ** 2 for x in excess) / (len(excess) - 1)) ** 0.5
    assert comparison["information_ratio"] == pytest.approx(mean / sd * 2.0)
