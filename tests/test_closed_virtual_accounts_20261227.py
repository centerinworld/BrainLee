"""종료 계좌는 기록을 남긴 채 합계와 매수에서만 빠진다(2026-12-27 사용자 결정)."""
import inspect
import sqlite3
from unittest import mock

import pytest
from fastapi import HTTPException

import routes.trend as trend
import scripts.compute_virtual_account_equity_20260925 as equity
from virtual_trading_ledger import CLOSED_ACCOUNTS


class _Conn:
    def __init__(self, real):
        self._real = real

    def close(self):
        pass

    def __getattr__(self, name):
        return getattr(self._real, name)


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE peak_holding(id INTEGER PRIMARY KEY, stock_code TEXT, stock_name TEXT, sector TEXT,
        buy_price REAL, current_price REAL, quantity INTEGER, entry_date TEXT, hold_days INTEGER, profit_pct REAL,
        is_active INTEGER, strategy TEXT, detected_at TEXT, updated_at TEXT, entry_reason_text TEXT,
        entry_reason_json TEXT, entry_reason_updated_at TEXT, sell_price REAL, sold_at TEXT)""")
    conn.execute("""CREATE TABLE peak_trade(id INTEGER PRIMARY KEY, stock_name TEXT, tx_type TEXT, price REAL,
        quantity INTEGER, total_amount REAL, profit REAL, profit_pct REAL, tx_at TEXT, strategy TEXT)""")
    conn.execute("CREATE TABLE virtual_cash_accounts(strategy TEXT, initial_cash REAL, balance_krw REAL, updated_at TEXT)")
    conn.execute("""CREATE TABLE virtual_strategy_runs(id INTEGER PRIMARY KEY, strategy TEXT, run_at TEXT, status TEXT,
        sold_count INTEGER, bought_count INTEGER, message TEXT)""")
    return conn


def test_the_closed_accounts_are_the_seven_the_user_approved():
    assert CLOSED_ACCOUNTS == {"combo_474", "combo_510", "combo_539", "combo_546", "combo_605",
                               "turnover_100m", "momentum_mirror"}


def test_gate_refuses_new_buys_for_a_closed_account():
    with mock.patch.object(trend.db_compat, "connect_primary_db", side_effect=AssertionError("DB까지 가면 안 된다")):
        gate = trend._paper_buy_gate("005930", "combo_605", 1, 70_000)
    assert gate == {"decision": "BLOCKED_RISK", "reasons": ["closed_account"]}


@pytest.mark.parametrize("strategy", ["momentum_mirror", "combo_474"])
def test_buy_endpoint_refuses_a_closed_account_even_as_a_mirror(strategy):
    with mock.patch.object(trend, "_db", side_effect=AssertionError("DB까지 가면 안 된다")):
        with pytest.raises(HTTPException) as err:
            trend.trend_buy({"stock_name": "T", "stock_code": "005930", "buy_price": 1000, "quantity": 1,
                             "strategy": strategy, "mirror": True})
    assert err.value.status_code == 409
    assert err.value.detail["reasons"] == ["closed_account"]


def test_turnover_run_does_not_reopen_the_closed_account():
    conn = _conn()
    candidate = {"stock_code": "AAAAAA", "stock_name": "T", "close": 1000.0}
    with mock.patch.object(trend, "_db", return_value=_Conn(conn)), \
         mock.patch.object(trend, "_ensure_peak_holding_reason_columns"), \
         mock.patch.object(trend, "_rp_ticket_krw", return_value=1_000_000.0), \
         mock.patch.object(trend, "_turnover_fetch_candidates", return_value=[candidate]):
        result = trend.execute_turnover_now()
    assert result["bought"] == 0
    assert conn.execute("SELECT COUNT(*) FROM peak_holding").fetchone()[0] == 0


def _performance():
    conn = _conn()
    conn.executemany("INSERT INTO virtual_cash_accounts VALUES(?,?,?,'t')", [
        ("v_gc", 100.0, 40.0), ("value_mirror", 100.0, 80.0), ("combo_605", 100.0, 90.0)])
    conn.executemany("INSERT INTO peak_holding(stock_code,strategy,quantity,is_active,sold_at) VALUES(?,?,?,1,?)", [
        ("AAAAAA", "v_gc", 5, None), ("BBBBBB", "value_mirror", 7, "2026-10-19 23:11"), ("CCCCCC", "combo_605", 2, "")])
    with mock.patch.object(trend, "_db", return_value=_Conn(conn)), \
         mock.patch.object(trend, "_ensure_virtual_strategy_runs"), \
         mock.patch.object(trend, "_latest_price_pair", return_value=(10.0, 10.0, "d", "KRW")):
        return inspect.unwrap(trend.get_virtual_performance)()


def test_performance_separates_closed_accounts_from_the_operating_total():
    result = _performance()
    assert {k: v["closed"] for k, v in result["strategies"].items()} == {
        "v_gc": False, "value_mirror": False, "combo_605": True}
    assert result["totals"]["operating"] == {
        "accounts": 2, "initial_cash": 200, "cash": 120, "equity": 170, "return_pct": -15.0}
    assert result["totals"]["closed"] == {
        "accounts": 1, "initial_cash": 100, "cash": 90, "equity": 110, "return_pct": 10.0}


def test_already_sold_rows_are_not_valued_again():
    assert _performance()["strategies"]["value_mirror"]["equity"] == 80


def test_daily_total_uses_operating_accounts_only():
    assert equity.operating_accounts({"v_gc": 1.0, "combo_605": 1.0, "broken": 1.0}, {"broken"}) == ["v_gc"]
