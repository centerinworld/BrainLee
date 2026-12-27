"""Contract tests for high_profit_compound's integer-share/cost execution path.

The strategy used to record ``per_stock * gross_return`` and bypass the shared
fee/tax/slippage model.  These fixtures run the real ``backtest`` entrypoint
against a throwaway SQLite file so normal, stop, trail, and forced-liquidation
exits all prove the same cash/cost contract without touching a production DB.
"""
from __future__ import annotations

import pytest
pytest.importorskip("backtest_strategies.rank_accumulation", reason="missing tracked backtest strategy module")

import inspect
import json
import re
import sqlite3
from contextlib import ExitStack
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import backtest as bt
import backtest_common as bc
import run_registry
from backtest_strategies import high_profit_compound as hpc


ROOT = Path(__file__).resolve().parents[1]
START = "2023-06-01"
END = "2023-12-29"
CAPITAL_PER_SLOT = 1_000_000
MAX_POSITIONS = 3


def _business_days(start: str, end: str) -> list[str]:
    out = []
    day = date.fromisoformat(start)
    stop = date.fromisoformat(end)
    while day <= stop:
        if day.weekday() < 5:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def _schema(conn: sqlite3.Connection, *, market_cap_column: bool = True) -> None:
    cap_col = "market_cap REAL" if market_cap_column else "market_cap_missing REAL"
    conn.executescript(f"""
        CREATE TABLE price_history (
            stock_code TEXT, date TEXT, open REAL, high REAL, low REAL,
            close REAL, volume REAL, trade_amount REAL
        );
        CREATE TABLE stock_universe (
            stock_code TEXT, sector_large TEXT, market TEXT, {cap_col}
        );
        CREATE TABLE dart_insider_holdings (
            id INTEGER PRIMARY KEY, stock_code TEXT, rcept_no TEXT, rcept_dt TEXT,
            change_amount REAL, sp_stock_lmp_irds_cnt REAL
        );
        CREATE TABLE dart_contracts (
            id INTEGER PRIMARY KEY, stock_code TEXT, disclosed_at TEXT, rcept_no TEXT,
            contract_ratio_pct REAL, signal_strength INTEGER, updated_at TEXT
        );
        CREATE TABLE order_backlog (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
            rcept_no TEXT, backlog_amount REAL, collected_at TEXT
        );
        CREATE TABLE price_jump_audit (
            stock_code TEXT, event_date TEXT, price_ratio REAL, classification TEXT
        );
        CREATE TABLE corporate_action_events (
            stock_code TEXT, event_date TEXT, adjustment_status TEXT,
            backward_price_factor REAL, event_type TEXT
        );
        CREATE TABLE delisting_outcomes (
            stock_code TEXT, outcome_type TEXT, successor_stock_code TEXT,
            exchange_ratio REAL, successor_reference_date TEXT,
            cash_per_share REAL, status TEXT
        );
        CREATE TABLE backtest_runs (
            run_id TEXT PRIMARY KEY, name TEXT, strategy TEXT, start_date TEXT,
            end_date TEXT, per_stock REAL, max_pos INTEGER, status TEXT,
            total_return_pct REAL, profit_trades INTEGER, total_trades INTEGER,
            trades_json TEXT, summary_text TEXT
        );
    """)


def _price_row(conn: sqlite3.Connection, code: str, day: str, close: float,
               volume: float = 1_000_000) -> None:
    conn.execute(
        "INSERT INTO price_history VALUES (?,?,?,?,?,?,?,?)",
        (code, day, close, close, close, close, volume, close * volume),
    )


def _build_fixture(path: Path, *, market_cap: float | None = 5_000.0,
                   per_stock: float = CAPITAL_PER_SLOT,
                   candidates: tuple[str, ...] = ("000001", "000002", "000003"),
                   after_close_overrides: dict[str, list[float]] | None = None) -> None:
    conn = sqlite3.connect(path)
    try:
        _schema(conn)
        days = _business_days("2022-08-01", END)
        signal_i = days.index(START)
        pre = days[:signal_i + 1]
        for idx, code in enumerate(candidates):
            # A rising path with a 52-week low 20%+ below the signal close.
            for i, day in enumerate(pre):
                close = 8_000.0 + (2_000.0 * i / max(len(pre) - 1, 1))
                _price_row(conn, code, day, close, 2_000_000 if day == START else 1_000_000)
            after = days[signal_i + 1:]
            for i, day in enumerate(after):
                override = (after_close_overrides or {}).get(code)
                if override is not None and i < len(override):
                    close = override[i]
                elif idx == 0:    # 000001: trail after a +40% peak
                    close = [11_000, 12_000, 13_000, 14_000, 11_000][i] if i < 5 else 11_000
                elif idx == 1:    # 000002: -6% close triggers stop
                    close = 10_000 if i == 0 else 9_400
                else:             # 000003: remains open -> forced liquidation
                    close = 10_000
                _price_row(conn, code, day, close)
            conn.execute(
                "INSERT INTO dart_insider_holdings (stock_code,rcept_no,rcept_dt,change_amount,sp_stock_lmp_irds_cnt)"
                " VALUES (?,?,?,?,?)",
                (code, f"ins-{code}", "2023-05-01", 100, None),
            )
            conn.execute(
                "INSERT INTO dart_contracts (stock_code,disclosed_at,rcept_no,contract_ratio_pct,signal_strength,updated_at)"
                " VALUES (?,?,?,?,?,?)",
                (code, "20230501", f"ctr-{code}", 25.0, 2, "2023-05-01 09:00:00"),
            )
            conn.execute(
                "INSERT INTO stock_universe (stock_code,sector_large,market,market_cap) VALUES (?,?,?,?)",
                (code, "IT", "KOSPI", market_cap),
            )
        conn.commit()
    finally:
        conn.close()


def _run(path: Path, run_id: str, **overrides):
    spec: dict = {}
    artifacts: dict = {}
    evidence: list = []

    def persist(self, rid, trades):
        entries, rows = self.rows_for(trades)
        verdict = bc.evaluate_signal_evidence(self.strategy, entries, rows)
        evidence.append({"entries": entries, "rows": rows, "verdict": verdict})
        return verdict

    def record_spec(rid, strategy, engine_version, params, **kwargs):
        spec.update({"run_id": rid, "strategy": strategy, "engine_version": engine_version,
                     "params": params, **kwargs})

    def record_artifacts(rid, initial_cash, final_cash, **kwargs):
        artifacts.update({"run_id": rid, "initial_cash": initial_cash,
                          "final_cash": final_cash, **kwargs})

    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(hpc, "DB_PATH", str(path)))
        stack.enter_context(mock.patch.object(hpc, "_record_run_spec", record_spec))
        stack.enter_context(mock.patch.object(hpc, "_register_execution_artifacts", record_artifacts))
        stack.enter_context(mock.patch.object(bc.SignalEvidenceLedger, "persist", persist))
        stack.enter_context(mock.patch.object(bc, "confirmed_end_date", lambda end, conn=None: end))
        stack.enter_context(mock.patch.object(bc, "record_requested_end", lambda *a, **k: None))
        rid = bt.run_backtest_high_profit_compound(
            START, END, per_stock=overrides.pop("per_stock", CAPITAL_PER_SLOT),
            max_positions=overrides.pop("max_positions", MAX_POSITIONS),
            run_id=run_id, **overrides,
        )

    conn = sqlite3.connect(path)
    try:
        row = conn.execute(
            "SELECT trades_json, summary_text, total_return_pct, total_trades "
            "FROM backtest_runs WHERE run_id=?", (rid,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    return {
        "rid": rid,
        "trades": json.loads(row[0]),
        "trades_json": row[0],
        "summary": row[1],
        "total_return_pct": row[2],
        "total_trades": row[3],
        "spec": spec,
        "artifacts": artifacts,
        "evidence": evidence,
    }


def test_real_runner_uses_integer_qty_cash_ledger_and_shared_costs(tmp_path):
    path = tmp_path / "hpc.db"
    _build_fixture(path)
    result = _run(path, "hpc_cost_1", stop=-0.05, trail=-0.20, trail_activate_pct=0.05)

    trades = result["trades"]
    assert len(trades) == 3
    assert {t["reason"] for t in trades} >= {"stop", "trail", "end"}
    assert result["spec"]["engine_version"] == "v13_int_qty_cost_v1"
    assert result["spec"]["params"]["integer_shares"] is True
    assert result["spec"]["params"]["cost_model"] == "common_net_profit"
    assert result["spec"]["market_cap_mode"] == "current"
    assert result["artifacts"]["asof_mktcap"] is False

    for trade in trades:
        assert isinstance(trade["qty"], int) and trade["qty"] > 0
        trade_date = trade["sell_date"] if trade["reason"] != "end" else trade["sell_date"]
        expected_net, expected_pct = bc.common_net_profit(
            trade["entry"], trade["exit"], trade["qty"], 5_000.0, trade_date, True,
        )
        assert trade["pnl"] == expected_net
        assert trade["pnl_pct"] == expected_pct
        assert trade["gross_pnl"] > trade["pnl"]
        assert trade["fees"] > 0 and trade["tax"] > 0 and trade["slippage"] > 0
        assert abs(trade["costs"] - (trade["fees"] + trade["tax"] + trade["slippage"])) <= 2

    total_pnl = sum(t["pnl"] for t in trades)
    assert abs(result["artifacts"]["final_cash"] - (CAPITAL_PER_SLOT * MAX_POSITIONS + total_pnl)) <= 1
    assert result["total_trades"] == len(trades)
    assert "비용=공통" in result["summary"]
    assert "최소현금=" in result["summary"]

    assert result["evidence"]
    verdict = result["evidence"][0]["verdict"]
    assert verdict["passed"] is True
    assert verdict["pit_grade"] == "point_in_time_verified"
    assert {row["dataset"] for row in result["evidence"][0]["rows"]} >= {
        "dart_insider_holdings", "catalyst_disclosure",
    }


def test_missing_market_cap_fails_closed_without_a_free_cost_result(tmp_path):
    path = tmp_path / "hpc_missing_cap.db"
    _build_fixture(path, market_cap=None, candidates=("000001",))
    result = _run(path, "hpc_missing_cap", max_positions=1)
    assert result["trades"] == []
    assert "시총누락=1" in result["summary"]
    assert "최소현금=1000000" in result["summary"]
    assert result["artifacts"]["final_cash"] == CAPITAL_PER_SLOT


def test_missing_market_cap_column_aborts_instead_of_running_cost_free(tmp_path):
    path = tmp_path / "hpc_no_cap_column.db"
    conn = sqlite3.connect(path)
    try:
        _schema(conn, market_cap_column=False)
        conn.commit()
    finally:
        conn.close()
    try:
        _run(path, "hpc_no_cap_column", max_positions=1, per_stock=CAPITAL_PER_SLOT)
    except RuntimeError as exc:
        assert "stock_universe.market_cap" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("missing market_cap column must fail closed")


def test_buy_affordability_never_goes_negative(tmp_path):
    path = tmp_path / "hpc_afford.db"
    _build_fixture(path, candidates=("000001",))
    result = _run(path, "hpc_afford", per_stock=1_000, max_positions=1)
    assert result["trades"] == []
    assert "최소현금=1000" in result["summary"]
    assert result["artifacts"]["final_cash"] == 1_000

    qty, cash_out = hpc._buy_quantity(10_000, 1_000, 0.002)
    assert (qty, cash_out) == (0, 0.0)
    qty, cash_out = hpc._buy_quantity(10_000, 1_000_000, 0.002)
    assert qty == 99 and cash_out <= 1_000_000


def test_corporate_action_quantity_must_stay_integral():
    assert hpc._integer_rebased_qty(198.0, "000001", "2023-07-03") == 198
    assert hpc._integer_rebased_qty(99, "000001", "2023-07-03") == 99
    try:
        hpc._integer_rebased_qty(10.5, "000001", "2023-07-03")
    except RuntimeError as exc:
        assert "fractional share quantity" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("fractional post-corporate-action quantity must fail closed")


def test_real_runner_take_profit_and_max_hold_fill_at_next_open(tmp_path):
    signal_days = _business_days(START, END)
    buy_day = signal_days[1]
    decision_day = signal_days[2]
    sell_day = signal_days[3]

    tp_path = tmp_path / "hpc_tp.db"
    _build_fixture(
        tp_path, candidates=("000001",),
        after_close_overrides={"000001": [11_000, 12_000, 12_500]},
    )
    tp_result = _run(
        tp_path, "hpc_tp", per_stock=CAPITAL_PER_SLOT, max_positions=1,
        tp=0.05, stop=-0.05, trail=-0.20, trail_activate_pct=0.50,
    )
    assert len(tp_result["trades"]) == 1
    tp_trade = tp_result["trades"][0]
    assert tp_trade["reason"] == "tp"
    assert tp_trade["buy_date"] == buy_day
    assert tp_trade["signal_date"] == decision_day
    assert tp_trade["sell_date"] == sell_day
    assert tp_trade["exit"] == 12_500.0
    assert isinstance(tp_trade["qty"], int) and tp_trade["qty"] > 0
    assert tp_trade["costs"] > 0

    hold_path = tmp_path / "hpc_max_hold.db"
    _build_fixture(
        hold_path, candidates=("000001",),
        after_close_overrides={"000001": [11_000, 11_000, 11_000]},
    )
    hold_result = _run(
        hold_path, "hpc_max_hold", per_stock=CAPITAL_PER_SLOT, max_positions=1,
        max_hold=1, stop=-0.99, trail=-0.99, trail_activate_pct=0.99, tp=999.0,
    )
    assert len(hold_result["trades"]) == 1
    hold_trade = hold_result["trades"][0]
    assert hold_trade["reason"] == "end"
    assert hold_trade["signal_date"] == decision_day
    assert hold_trade["sell_date"] == sell_day
    assert hold_trade["exit"] == 11_000.0
    assert hold_trade["gross_pnl"] == 0
    assert hold_trade["costs"] > 0
    assert hold_trade["pnl"] < 0


def test_partial_quantity_settlement_uses_shared_cost_model():
    invested = 10_000.0 * 100 * (1.0 + bc._tx_cost(5_000.0, "2023-06-01")[0])
    full = hpc._settle_exit(10_000, 11_000, 100, 5_000.0, "2023-06-01", invested=invested)
    first = hpc._settle_exit(10_000, 11_000, 100, 5_000.0, "2023-06-01",
                             invested=invested, sell_qty=40)
    rest = hpc._settle_exit(10_000, 11_000, 100, 5_000.0, "2023-06-01",
                            invested=invested, sell_qty=60)
    expected_first, expected_pct = bc.common_net_profit(10_000, 11_000, 40, 5_000.0,
                                                        "2023-06-01", True)
    assert first[1] == expected_first
    assert first[2] == expected_pct
    assert 0 < first[0] < full[0]
    assert abs((first[1] + rest[1]) - full[1]) <= 1
    assert abs((first[0] + rest[0]) - full[0]) <= 1


def test_result_serialization_is_deterministic(tmp_path):
    path = tmp_path / "hpc_deterministic.db"
    _build_fixture(path)
    first = _run(path, "hpc_det", stop=-0.05, trail=-0.20, trail_activate_pct=0.05)
    second = _run(path, "hpc_det", stop=-0.05, trail=-0.20, trail_activate_pct=0.05)
    assert first["trades_json"] == second["trades_json"]
    assert first["summary"] == second["summary"]
    assert first["total_return_pct"] == second["total_return_pct"]


def test_real_runner_file_sink_never_opens_a_writable_db(tmp_path, monkeypatch):
    path = tmp_path / "hpc_sink.db"
    _build_fixture(path, candidates=("000001",))
    sink = tmp_path / "sink"
    sink.mkdir()
    calls: list[bool] = []

    class ReadOnlyResult:
        def fetchone(self):
            return None

        def fetchall(self):
            return []

    class ReadOnlyConnection:
        def execute(self, sql, params=()):
            text = str(sql).strip().upper()
            assert not any(text.startswith(word) for word in
                           ("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP")), text
            return ReadOnlyResult()

        def close(self):
            pass

    def guarded_connect(*, readonly=False, **kwargs):
        calls.append(bool(readonly))
        if not readonly:
            raise AssertionError("file-sink run opened a writable DB connection")
        return ReadOnlyConnection()

    monkeypatch.setenv("BT_FILE_SINK_DIR", str(sink))
    monkeypatch.setattr(bc, "connect_primary_db", guarded_connect)
    monkeypatch.setattr(run_registry, "connect_primary_db", guarded_connect)
    monkeypatch.setattr(bc, "_GIT_COMMIT_CACHE", "test-head")
    monkeypatch.setattr(hpc, "DB_PATH", str(path))
    # The file-sink boundary makes every backtest-owned SQLite open read-only;
    # this throwaway fixture is the runner's own isolated result store.
    monkeypatch.setattr(hpc, "sqlite3", sqlite3)
    monkeypatch.setattr(bc, "confirmed_end_date", lambda end, conn=None: end)
    monkeypatch.setattr(bc, "record_requested_end", lambda *a, **k: None)
    monkeypatch.setattr(bc.SignalEvidenceLedger, "persist", lambda self, rid, trades: None)

    rid = bt.run_backtest_high_profit_compound(
        START, END, per_stock=CAPITAL_PER_SLOT, max_positions=1, run_id="hpc_sink",
    )

    spec_path = sink / f"run_spec_{rid}.json"
    assert spec_path.exists()
    spec = json.loads(spec_path.read_text())
    assert spec["file_sink_only"] is True
    assert spec["engine_version"] == "v13_int_qty_cost_v1"
    assert spec["parameter_json"]["integer_shares"] is True
    assert spec["parameter_json"]["cost_model"] == "common_net_profit"
    assert list(sink.glob(f"artifact_{spec['run_hash']}_*.json"))
    assert calls and all(calls)


def test_static_guard_has_no_gross_return_shortcut():
    src = inspect.getsource(hpc)
    assert "common_net_profit(" in src
    assert "_settle_exit(" in src
    assert "_buy_quantity(" in src
    assert "cands.sort(key=lambda row: (-row[1], row[0]))" in src
    assert "_rebase_positions_for_corp_actions(_ca_factors, holdings, _ca_prev_day, date, ('entry', 'peak'), 'qty')" in src
    assert "_integer_rebased_qty(_h[\"qty\"], _code, date)" in src
    assert "asof_mktcap=False" in src
    banned = (
        r"per_stock\s*\*\s*(?:realized_)?pnl",
        r'"pnl"\s*:\s*round\(per_stock',
        r"cash\s*\+=\s*per_stock",
    )
    for pattern in banned:
        assert re.search(pattern, src) is None, pattern
    settle_src = inspect.getsource(hpc._settle_exit)
    assert "common_net_profit(" in settle_src
    runner_src = inspect.getsource(hpc.run_backtest_high_profit_compound)
    assert runner_src.count("_settle_exit(") >= 2
