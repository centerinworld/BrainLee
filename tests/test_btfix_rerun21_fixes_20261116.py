"""Regression contracts for the RERUN-21 shared-engine fixes (2026-11-16)."""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from btfix_p0_3 import (
    deflated_sharpe_ratio,
    selection_adjusted_sharpe_probability,
)
from btfix_p0_4 import (
    BenchmarkCoverageError,
    CostModel,
    equal_weight_series,
    load_index_series,
    load_pit_universe_prices,
)
from btfix_p1_6 import load_late_terminal_events

ROOT = Path(__file__).resolve().parents[1]


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class _PitConn:
    """Two-day PIT universe where A leaves and B enters on day two."""

    def __init__(self, end_date):
        self.end_date = end_date
        self.calls = 0

    def execute(self, sql, params=()):
        self.calls += 1
        if "security_master_history" in sql:
            day = str(params[0])
            if day == "2024-01-02":
                return _Result([("A", self.end_date)])
            return _Result([("B", None)])
        if "FROM price_history" in sql:
            return _Result([
                ("A", "2024-01-02", 100.0),
                ("B", "2024-01-02", 100.0),
                ("B", "2024-01-03", 200.0),
            ])
        if "FROM stock_price_daily" in sql:
            return _Result([])
        raise AssertionError(sql)


class _IndexConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=()):
        if "FROM price_history" in sql:
            return _Result(self.rows)
        if "FROM stock_price_daily" in sql:
            return _Result([])
        raise AssertionError(sql)


def test_round_to_tick_does_not_import_live_router_with_import_time_ddl():
    code = (
        "import sys, btfix_p1_5 as p; "
        "print(p.round_to_tick(12345, 'buy', '2024-01-02')); "
        "print('routes.kis_trading' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, text=True,
                         capture_output=True, check=True).stdout.splitlines()
    assert float(out[0]) > 0
    assert out[1] == "False"


def test_late_terminal_events_prefers_krx_and_records_date_conflict():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference"
                 "(stock_code TEXT, effective_to TEXT, source TEXT, source_note TEXT)")
    conn.executemany("INSERT INTO krx_security_reference VALUES (?,?,?,?)", [
        ("347140", "2022-10-31", "KRX_OPEN_API_DAILY_HISTORY", ""),
        ("347140", "2022-11-01", "FinanceDataReader:KRX-DELISTING", ""),
    ])
    events = load_late_terminal_events(conn, {"347140": "2022-10-28"}, grace_days=10)
    event = events["347140"]
    assert event.event_date == "2022-10-31"
    assert event.krx_event_date == "2022-10-31"
    assert event.outcome_event_date == "2022-11-01"
    assert event.date_conflict is True


def test_late_terminal_events_refuses_evidence_outside_the_grace_window():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference"
                 "(stock_code TEXT, effective_to TEXT, source TEXT, source_note TEXT)")
    conn.execute("INSERT INTO krx_security_reference VALUES (?,?,?,?)",
                 ("000001", "2022-12-30", "KRX_OPEN_API_DAILY_HISTORY", ""))
    assert load_late_terminal_events(conn, {"000001": "2022-10-28"}, grace_days=10) == {}


def test_calc_metrics_tolerates_a_trade_without_profit_fields():
    from backtest_common import _calc_metrics

    trades = [
        {"stock_code": "A", "profit_amt": 10.0, "exit_date": "2024-01-02"},
        {"stock_code": "B", "exit_date": "2024-01-03"},
    ]
    equity = [{"date": "2024-01-02", "equity": 100.0},
              {"date": "2024-01-03", "equity": 110.0}]
    metrics = _calc_metrics(trades, equity, "2024-01-02", "2024-01-03", 100.0)
    assert metrics["total_trades"] == 2
    assert metrics["profit_trades"] == 1
    assert metrics["total_profit_amt"] == 10


def test_marked_position_releases_market_value_so_entry_fee_stays_paid():
    from backtest_common import _marked_position_result

    initial, commitment, qty, curr = 100_000.0, 1_010.0, 10.0, 110.0
    mark_value, profit_amt, profit_pct = _marked_position_result(curr, qty, commitment)
    assert mark_value == pytest.approx(1100.0)
    assert profit_amt == pytest.approx(90.0)
    assert profit_pct == pytest.approx(90.0 / 1010.0 * 100.0)
    final_cash = initial - commitment + mark_value
    assert final_cash == pytest.approx(initial + profit_amt)


def test_pit_dated_exit_is_marked_and_undated_exit_fails_closed():
    prices, counts, universe, exits = load_pit_universe_prices(
        _PitConn("2024-01-02"), ["2024-01-02", "2024-01-03"])
    assert prices["2024-01-03"]["A"] == 100.0
    assert exits["evidence"]["A"] == "2024-01-02"
    assert exits["true_gap_count"] == 0
    assert counts == {"2024-01-02": 1, "2024-01-03": 1}
    with pytest.raises(BenchmarkCoverageError, match="prior-universe next-close"):
        load_pit_universe_prices(_PitConn(None), ["2024-01-02", "2024-01-03"])


def test_pit_query_excludes_preferred_suffix_k():
    seen = []

    class Recorder:
        def execute(self, sql, params=()):
            seen.append(sql)
            return _Result([])

    from btfix_p0_4 import _pit_universe
    _pit_universe(Recorder(), "2024-01-02")
    assert "stock_code NOT LIKE '%K'" in seen[0]


def test_equal_weight_marks_a_dated_exit_instead_of_dropping_it():
    days = ["2024-01-02", "2024-01-03"]
    prices = {days[0]: {"A": 100.0, "B": 100.0},
              days[1]: {"A": 100.0, "B": 200.0}}
    universe = {days[0]: {"A", "B"}, days[1]: {"B"}}
    exits = {"marks": {days[1]: {"A": 100.0}}, "evidence": {"A": "2024-01-02"}}
    no_cost = CostModel(fee_rate=0.0, sell_tax_by_year={2024: 0.0})
    curve = equal_weight_series(prices, {"2024-01-02": 2, "2024-01-03": 1},
                                days, 100.0, no_cost, universe, exits=exits)
    assert curve[1] == pytest.approx(150.0)


def test_index_overlay_fills_only_holes_and_requires_ok_validation():
    conn = _IndexConn([("2024-01-02", 100.0), ("2024-01-03", 101.0)])
    overlay = {"symbol": "^KQ11", "source": "test",
               "series": {"2024-01-02": 100.0, "2024-01-03": 101.0, "2024-01-04": 102.0},
               "validation": {"status": "ok", "overlap_days": 200,
                              "max_relative_difference": 0.0}}
    result = load_index_series(conn, "KOSDAQ", ["2024-01-02", "2024-01-03", "2024-01-04"],
                               overlay=overlay)
    assert result["values"] == [100.0, 101.0, 102.0]
    assert result["sources"]["external_overlay"] == 1
    with pytest.raises(BenchmarkCoverageError, match="without an overlap validation"):
        load_index_series(conn, "KOSDAQ", ["2024-01-02", "2024-01-04"],
                          overlay={k: v for k, v in overlay.items() if k != "validation"})
    failed = {**overlay, "validation": {"status": "failed", "overlap_days": 200}}
    with pytest.raises(BenchmarkCoverageError, match="failed its canonical-overlap"):
        load_index_series(conn, "KOSDAQ", ["2024-01-02", "2024-01-04"], overlay=failed)


def test_selection_adjusted_probability_matches_dsr_for_the_winner():
    rng = np.random.default_rng(21)
    matrix = rng.normal(0.0004, 0.01, size=(4, 260))
    sharpes = matrix.mean(axis=1) / matrix.std(axis=1, ddof=1) * np.sqrt(252)
    winner = int(np.argmax(sharpes))
    dsr = deflated_sharpe_ratio(sharpes, matrix.shape[1], n_eff=4.0,
                                selected_returns=matrix[winner])
    cell = selection_adjusted_sharpe_probability(
        float(sharpes[winner]), sharpes, matrix.shape[1], n_eff=4.0,
        selected_returns=matrix[winner])
    assert cell["dsr_probability"] == pytest.approx(dsr["dsr_probability"], rel=1e-12)


def test_period_end_settlement_flush_keeps_cash_reconciliation_exact():
    """A final-session sale is a receivable, not vanished cash.

    v4 first pass showed ``cash_reconciliation`` short by exactly the net
    proceeds of sales executed in the last two simulated days: ``_credit_sale``
    parks them in ``settlement_pending`` for T+2 and nothing released them at
    period end.  Equity marks and the period-end flush must both include the
    receivable so ``final_cash == initial_cash + sum(profit_amt)``.
    """
    import backtest_common as bc

    initial = 100_000_000.0
    cost = 9_975_000.0
    sale_net = cost - 963_668.0          # loss-making end-period sale, net of costs
    cash = initial - cost                 # entry already paid at period start
    pending = [(2, sale_net)]
    positions_value = 0.0
    marked = cash + bc._settlement_pending_total(pending) + positions_value
    assert marked == pytest.approx(initial + (sale_net - cost))
    cash += bc._settlement_pending_total(pending)
    pending.clear()
    assert cash == pytest.approx(initial + (sale_net - cost))
    assert pending == []


def test_settlement_pending_total_is_read_only():
    import backtest_common as bc
    pending = [(1, 10.5), (2, -3.0)]
    assert bc._settlement_pending_total(pending) == pytest.approx(7.5)
    assert pending == [(1, 10.5), (2, -3.0)]
