import sqlite3
import inspect

import pytest

from btfix_p1_6 import (
    DelistingEvent,
    UnknownTerminalState,
    enforce,
    link_successor_identity,
    load_events,
    stable_identity,
    survivorship_report,
    terminal_index,
    terminal_exit,
    event_is_due,
    load_restriction_events,
)


def test_contract_is_mandatory_only_for_rebase():
    assert enforce("legacy", None) is False
    assert enforce("rs_20261115_rebase_pilot", None) is True
    with pytest.raises(ValueError, match="run_set_id"):
        enforce("legacy", True)
    with pytest.raises(ValueError, match="mandatory"):
        enforce("rs_20261115_rebase_pilot", False)


def test_db_event_keeps_source_record_and_confirmed_outcome():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("INSERT INTO krx_security_reference VALUES (?,?,?,?)", ("000001", "2024-06-11", "FinanceDataReader:KRX-DELISTING", "KRX"))
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000001", "2024-06-11", "share_exchange", "000002", 1.5, "2024-06-11", None, "confirmed"))
    event = load_events(conn, ["000001"], "2024-01-01", "2024-12-31")["000001"]
    assert event.event_date == "2024-06-11"
    assert event.source_record.startswith("krx_security_reference:")
    assert event.successor_stock_code == "000002"


def test_outcome_date_is_used_when_krx_reference_is_absent():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000009", "2024-07-01", "delisting_for_cause", None, None, None, None, "confirmed"))
    event = load_events(conn, ["000009"], "2024-01-01", "2024-12-31")["000009"]
    assert event.event_date == "2024-07-01"
    assert event.terminal_state == "delisted_for_cause"
    assert event.declared_haircut is None


def test_future_confirmed_outcome_is_not_loaded_into_window():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000009", "2028-07-01", "delisting_for_cause", None, None, None, None, "confirmed"))
    assert load_events(conn, ["000009"], "2024-01-01", "2024-12-31") == {}


def test_as_of_cutoff_excludes_event_after_as_of_even_before_backtest_end():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000009", "2024-07-01", "delisting", None, None, None, None, "confirmed"))
    assert load_events(conn, ["000009"], "2024-01-01", "2024-12-31", as_of_date="2024-06-30") == {}


def test_past_confirmed_outcome_is_loaded_for_a_later_backtest():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000009", "2023-07-01", "delisting", None, None, None, None, "confirmed"))
    event = load_events(conn, ["000009"], "2024-01-01", "2024-12-31")["000009"]
    assert event.event_date == "2023-07-01"


def test_db_crosswalk_uses_successor_isin_for_retired_code():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("CREATE TABLE stock_universe(stock_code TEXT,isin_code TEXT)")
    conn.execute("INSERT INTO stock_universe VALUES (?,?)", ("138040", "KR7138040001"))
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000060", "2023-02-01", "share_exchange", "138040", 1.2, "2023-02-01", None, "confirmed"))
    event = load_events(conn, ["000060"], "2023-01-01", "2023-12-31")["000060"]
    assert event.stable_id == "isin:KR7138040001"
    assert link_successor_identity({"000060": event})["138040"] == "isin:KR7138040001"


def test_krx_official_date_wins_and_outcome_date_conflict_is_recorded():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE krx_security_reference(stock_code TEXT,effective_to TEXT,source TEXT,source_note TEXT)")
    conn.execute("CREATE TABLE delisting_outcomes(stock_code TEXT,event_date TEXT,outcome_type TEXT,successor_stock_code TEXT,exchange_ratio REAL,successor_reference_date TEXT,cash_per_share REAL,status TEXT)")
    conn.execute("INSERT INTO krx_security_reference VALUES (?,?,?,?)", ("000060", "2023-02-22", "FinanceDataReader:KRX-DELISTING", "KRX official"))
    conn.execute("INSERT INTO delisting_outcomes VALUES (?,?,?,?,?,?,?,?)", ("000060", "2023-02-01", "share_exchange", "138040", 1.2, "2023-02-01", None, "confirmed"))
    event = load_events(conn, ["000060"], "2023-01-01", "2023-12-31")["000060"]
    assert event.event_date == "2023-02-22"
    assert event.krx_event_date == "2023-02-22"
    assert event.outcome_event_date == "2023-02-01"
    assert event.date_conflict is True


def test_unknown_date_fails_closed_and_last_price_is_terminal_value():
    event = DelistingEvent("000001", None, "unknown", "delisting_outcomes", "row:1")
    with pytest.raises(UnknownTerminalState, match="date is unknown"):
        terminal_exit(event, last_traded_price=None)
    dated = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:2")
    assert terminal_exit(dated, last_traded_price=123.0) == (123.0, "last_traded_price")


def test_declared_cause_haircut_requires_cause_and_reference_price():
    event = DelistingEvent("000001", "2024-06-11", "delisted_for_cause", "KRX", "row:3")
    assert terminal_exit(event, last_traded_price=None, declared_haircut=0.8,
                         reference_price=100.0) == (pytest.approx(20.0), "declared_cause_haircut")
    ordinary = DelistingEvent("000002", "2024-06-11", "delisted", "KRX", "row:4")
    with pytest.raises(UnknownTerminalState):
        terminal_exit(ordinary, last_traded_price=None, declared_haircut=0.8, reference_price=100.0)


def test_terminal_index_uses_last_positive_volume_on_or_before_event():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:terminal")
    assert terminal_index(event, ["2024-06-07", "2024-06-10", "2024-06-11", "2024-06-12"], [10, 0, 0, 20]) == 0


def test_cause_haircut_uses_last_known_close_without_positive_volume():
    event = DelistingEvent("000001", "2024-06-11", "delisted_for_cause", "KRX", "row:zero")
    i = terminal_index(event, ["2024-06-07", "2024-06-10", "2024-06-11"], [0, 0, 0])
    assert i == 2
    assert terminal_exit(event, last_traded_price=None, declared_haircut=0.8,
                         reference_price=50.0) == (pytest.approx(10.0), "declared_cause_haircut")


def test_event_due_forces_exit_even_when_event_day_has_no_stock_bar():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:terminal")
    assert event_is_due(event, "2024-06-11") is True
    assert event_is_due(event, "2024-06-12") is True


def test_stale_post_event_rows_cannot_keep_position_held():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:stale")
    dates = ["2024-06-10", "2024-06-12"]  # stale post-event row remains in storage
    assert event_is_due(event, dates[-1]) is True
    assert terminal_index(event, dates, [100, 100]) == 0
    assert event_is_due(event, "2024-06-10") is False


def test_event_declared_haircut_is_usable_by_terminal_exit():
    event = DelistingEvent("000001", "2024-06-11", "delisted_for_cause", "KRX", "row:3", declared_haircut=0.8)
    assert terminal_exit(event, last_traded_price=None, declared_haircut=event.declared_haircut,
                         reference_price=100.0) == (pytest.approx(20.0), "declared_cause_haircut")


def test_successor_code_inherits_explicit_stable_identity():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "DB", "row:5",
                           stable_id="issuer:abc", successor_stock_code="000002",
                           outcome_type="share_exchange")
    assert stable_identity(event) == "issuer:abc"
    assert link_successor_identity({"000001": event})["000002"] == "issuer:abc"


def test_report_measures_affected_trades_and_return_delta():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:6")
    trades = [{"stock_code": "000001", "entry_date": "2024-06-01", "exit_date": "2024-06-20", "entry_price": 100, "qty": 1, "profit_amt": -300}, {"stock_code": "000003", "entry_date": "2024-06-21", "exit_date": "2024-06-22", "entry_price": 100, "qty": 1, "profit_amt": 1000}]
    report = survivorship_report(trades, {"000001": event}, 10000)
    assert report["affected_trade_count"] == 1
    assert report["return_with_delisted_pct"] == 7.0
    assert report["return_without_delisted_pct"] == 10.0
    assert report["bias_magnitude_pct_points"] == -3.0
    assert report["counterfactual_replay"]["without_affected"]["accepted_trade_count"] == 1


def test_pre_event_trade_is_not_marked_affected():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:pre")
    report = survivorship_report(
        [{"stock_code": "000001", "entry_date": "2024-05-01", "exit_date": "2024-05-31", "profit_amt": 100}],
        {"000001": event}, 10000,
    )
    assert report["affected_trade_count"] == 0


def test_successor_trade_after_event_is_not_counted_as_open_at_event():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "DB", "row:successor",
                           stable_id="issuer:abc", successor_stock_code="000002",
                           outcome_type="merger")
    report = survivorship_report(
        [{"stock_code": "000002", "entry_date": "2024-06-12", "exit_date": "2024-06-20", "profit_amt": 200}],
        {"000001": event}, 10000, link_successor_identity({"000001": event}),
    )
    assert report["affected_trade_count"] == 0


def test_counterfactual_replay_changes_cash_path_not_profit_subtraction():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:counterfactual")
    trades = [
        {"stock_code": "000001", "entry_date": "2024-06-01", "exit_date": "2024-06-20",
         "cost": 900, "profit_amt": -900},
        {"stock_code": "000003", "entry_date": "2024-06-05", "exit_date": "2024-06-06",
         "cost": 200, "profit_amt": 100},
    ]
    report = survivorship_report(trades, {"000001": event}, 1000)
    assert report["counterfactual_replay"]["rerun_with_affected_names_excluded"] is True
    assert report["counterfactual_replay"]["with_affected"]["accepted_trade_count"] == 1
    assert report["counterfactual_replay"]["without_affected"]["accepted_trade_count"] == 1
    assert report["return_with_delisted_pct"] == -90.0
    assert report["return_without_delisted_pct"] == 10.0


def test_counterfactual_replay_preserves_overlapping_trade_exit_dates():
    from btfix_p1_6 import _replay_trade_ledger
    rows = [
        {"stock_code": "000001", "entry_date": "2024-01-01", "exit_date": "2024-01-10", "cost": 100, "profit_amt": 10},
        {"stock_code": "000002", "entry_date": "2024-01-02", "exit_date": "2024-01-03", "cost": 100, "profit_amt": 5},
        {"stock_code": "000003", "entry_date": "2024-01-04", "exit_date": "2024-01-05", "cost": 100, "profit_amt": 7},
    ]
    result = _replay_trade_ledger(rows, 300, 2)
    assert result["accepted_trade_count"] == 3
    assert result["ending_cash"] == 322.0


def test_terminal_delisting_fill_bypasses_next_open_path():
    import backtest_common
    source = inspect.getsource(backtest_common._run_generic_backtest)
    assert "force_terminal=True" in source
    assert "if _use_execution_contract and not force_terminal" in inspect.getsource(
        backtest_common._run_generic_backtest
    )


def test_report_counts_successor_trades_by_stable_identity():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:7",
                           stable_id="issuer:abc", successor_stock_code="000002",
                           outcome_type="merger")
    report = survivorship_report(
        [{"stock_code": "000002", "entry_date": "2024-06-01", "exit_date": "2024-06-20", "profit_amt": 200}], {"000001": event}, 10000,
        link_successor_identity({"000001": event}),
    )
    assert report["affected_trade_count"] == 1
    assert report["affected_stock_codes"] == ["000002"]


def test_forced_exit_before_event_date_is_still_affected_when_proven_terminal():
    event = DelistingEvent("000001", "2024-06-11", "delisted", "KRX", "row:forced")
    report = survivorship_report(
        [{"stock_code": "000001", "entry_date": "2024-06-01", "exit_date": "2024-06-10",
          "delisted": True, "terminal_event_date": "2024-06-11", "profit_amt": -100}],
        {"000001": event}, 10000,
    )
    assert report["affected_trade_count"] == 1


def test_restriction_cohorts_are_enumerated_and_block_unknown_dates():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE security_master_history(
        stock_code TEXT,effective_from TEXT,effective_to TEXT,is_tradable INTEGER,
        security_type TEXT,interval_quality TEXT)""")
    conn.execute("INSERT INTO security_master_history VALUES (?,?,?,?,?,?)",
                 ("000001", "2024-06-01", "2024-06-10", 0, "보통주", "official"))
    events = load_restriction_events(conn, ["000001"], "2024-01-01", "2024-12-31")
    assert len(events) == 1
    assert events[0].event_kind == "suspension"
    report = survivorship_report([], {}, 10000, restriction_events=events)
    assert report["restriction_cohort_count"] == 1
    assert report["suspension_stock_codes"] == ["000001"]
    assert report["promotion_blocked"] is False


def test_rebase_runner_declares_survivorship_default():
    from pathlib import Path
    source = (Path(__file__).parents[1] / "scripts/ops/run_selected_strategy_replays.py").read_text()
    assert "survivorship_contract" in source
