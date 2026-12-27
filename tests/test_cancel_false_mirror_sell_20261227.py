"""스탁이지 접속 장애로 잘못 기록된 가상 매도를 취소 기록으로 되돌린다(원래 매도 행은 보존).

2026-10-19 23:11 value_mirror 10건: 사이트에는 계속 보유 중인데 '사라짐'으로 오인해 매도했다."""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import virtual_trading_ledger as vtl  # noqa: E402
from scripts import compute_virtual_account_equity_20260925 as equity  # noqa: E402
from scripts.ops import cancel_false_mirror_sells_20261227 as ops  # noqa: E402
from scripts.ops import check_stockeasy_mirror as mirror  # noqa: E402

SOLD_AT = "2026-10-19 23:11"
NOW = "2026-12-27 16:30:00"


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setattr(vtl, "_SCHEMA_READY", True)
    c = sqlite3.connect(":memory:")
    c.executescript(vtl.DDL)
    c.execute("""CREATE TABLE peak_holding(id INTEGER PRIMARY KEY, stock_code TEXT, stock_name TEXT, buy_price REAL,
        quantity INTEGER, strategy TEXT, is_active INTEGER, sell_price REAL, sold_price REAL, sold_at TEXT,
        current_price REAL, updated_at TEXT)""")
    c.execute("""CREATE TABLE peak_trade(id INTEGER PRIMARY KEY, holding_id INTEGER, stock_name TEXT, tx_type TEXT,
        price REAL, quantity INTEGER, total_amount REAL, profit REAL, profit_pct REAL, tx_at TEXT, strategy TEXT)""")
    _position(c, 403, "AAAAAA", trade_id=1602, active=1)
    yield c


def _position(c, hid, code, trade_id, active, strategy="value_mirror"):
    c.execute("INSERT INTO peak_holding VALUES(?,?,?,1000,10,?,?,800,800,?,700,NULL)", (hid, code, code, strategy, active, SOLD_AT))
    c.execute("INSERT INTO peak_trade VALUES(?,?,?,'sell',800,10,8000,-2000,-20,?,?)", (trade_id, hid, code, SOLD_AT, strategy))
    common = dict(strategy=strategy, initial_cash=100_000.0, stock_code=code, stock_name=code, holding_id=hid, quantity=10)
    vtl.record_trade(c, side="buy", price=1000, ref_key=f"buy:{hid}", occurred_at="2026-10-08", **common)
    vtl.record_trade(c, side="sell", price=800, ref_key=f"peak_trade:{trade_id}", occurred_at=SOLD_AT, gross_profit=-2000, **common)


def _account(c):
    return c.execute("SELECT balance_krw,total_fees,total_taxes,total_slippage,realized_pnl_gross,realized_pnl_net "
                     "FROM virtual_cash_accounts WHERE strategy='value_mirror'").fetchone()


def test_cancel_restores_account_to_after_buy_and_keeps_the_sell_row(conn):
    buy_delta = conn.execute("SELECT cash_delta FROM virtual_cash_ledger WHERE event_type='buy'").fetchone()[0]
    assert vtl.cancel_sell(conn, "peak_trade:1602", occurred_at=NOW)["inserted"]
    balance, fees, taxes, _slip, gross, net = _account(conn)
    assert balance == pytest.approx(100_000 + buy_delta)
    assert (taxes, gross, net) == pytest.approx((0, 0, 0))
    assert fees == pytest.approx(1000 * 10 * vtl.BUY_COMMISSION_RATE)
    kinds = [r[0] for r in conn.execute("SELECT event_type FROM virtual_cash_ledger ORDER BY id")]
    assert kinds == ["buy", "sell", "sell_cancel"]
    assert conn.execute("SELECT closed_at FROM virtual_position_costs WHERE holding_id=403").fetchone()[0] is None


def test_cancel_twice_changes_nothing(conn):
    vtl.cancel_sell(conn, "peak_trade:1602", occurred_at=NOW)
    before = _account(conn)
    assert not vtl.cancel_sell(conn, "peak_trade:1602", occurred_at=NOW)["inserted"]
    assert _account(conn) == before


def test_cancel_refuses_a_buy_or_unknown_row(conn):
    for ref in ("buy:403", "peak_trade:9"):
        with pytest.raises(ValueError):
            vtl.cancel_sell(conn, ref, occurred_at=NOW)


def test_cancelled_sell_counts_as_still_bought(conn):
    assert not vtl.has_matching_buy(conn, "value_mirror", None, "AAAAAA")
    vtl.cancel_sell(conn, "peak_trade:1602", occurred_at=NOW)
    assert vtl.has_matching_buy(conn, "value_mirror", None, "AAAAAA")


def test_daily_equity_treats_cancelled_sell_as_never_sold():
    ev = pd.DataFrame([("buy", "buy:1"), ("sell", "peak_trade:1"), ("sell", "peak_trade:2"), ("sell_cancel", "cancel:peak_trade:1")],
                      columns=["event_type", "ref_key"])
    assert equity.drop_cancelled_sells(ev).ref_key.tolist() == ["buy:1", "peak_trade:2"]


def test_ops_reopens_holding_and_logs_a_cancel_trade(conn):
    items = ops.plan(conn, {1602: 403})
    ops.apply_cancel(conn, items, NOW)
    assert conn.execute("SELECT is_active,sold_at,sell_price,sold_price,quantity,buy_price FROM peak_holding WHERE id=403").fetchone() \
        == (1, None, None, None, 10, 1000)
    assert conn.execute("SELECT tx_type,holding_id,quantity,price,profit,tx_at FROM peak_trade ORDER BY id").fetchall() == [
        ("sell", 403, 10, 800, -2000, SOLD_AT), ("sell_cancel", 403, 10, 800, 2000, NOW)]


@pytest.mark.parametrize("sql", [
    "UPDATE peak_holding SET is_active=0 WHERE id=403",                       # 그 사이 정말 편출
    "UPDATE peak_holding SET sold_at='2026-12-28 15:30' WHERE id=403",        # 다른 매도
    "UPDATE peak_trade SET quantity=9 WHERE id=1602",                         # 기록 불일치
    "DELETE FROM virtual_cash_ledger WHERE ref_key='peak_trade:1602'",        # 입금 기록 없음
])
def test_ops_stops_when_a_row_is_not_what_was_approved(conn, sql):
    conn.execute(sql)
    with pytest.raises(SystemExit):
        ops.plan(conn, {1602: 403})


def test_real_sell_after_cancel_is_not_a_duplicate(conn):
    ops.apply_cancel(conn, ops.plan(conn, {1602: 403}), NOW)
    conn.execute("INSERT INTO peak_trade VALUES(1700,403,'AAAAAA','sell',900,10,9000,-1000,-10,'2026-12-28 15:30','value_mirror')")
    result, _, _ = mirror.duplicate_sell_measurement(conn)
    assert result["dup_by_holding_id"] == {}


def test_schema_is_checked_before_the_first_write(conn, monkeypatch):
    """스키마 확인은 별도 연결로 돈다 — 원장에 쓴 뒤 부르면 자기 트랜잭션을 기다리며 멈춘다(12-27 실측)."""
    writes_at_check = []
    start = conn.total_changes
    monkeypatch.setattr(vtl, "ensure_schema", lambda _conn=None: writes_at_check.append(conn.total_changes - start))
    vtl.cancel_sell(conn, "peak_trade:1602", occurred_at=NOW)
    assert writes_at_check[:1] == [0]
