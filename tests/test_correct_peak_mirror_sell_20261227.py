"""장애 중 하루 먼저 기록된 peak_mirror 매도를 스탁이지 실제 매도(10-20 179,000원)로 바로잡는다."""
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import virtual_trading_ledger as vtl  # noqa: E402
from scripts.ops import check_stockeasy_mirror as mirror  # noqa: E402
from scripts.ops import correct_peak_mirror_sell_20261227 as ops  # noqa: E402

NOW = "2026-12-27 17:00:00"


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setattr(vtl, "_SCHEMA_READY", True)
    c = sqlite3.connect(":memory:")
    c.executescript(vtl.DDL)
    c.execute("""CREATE TABLE peak_holding(id INTEGER PRIMARY KEY, stock_code TEXT, stock_name TEXT, buy_price REAL,
        quantity INTEGER, strategy TEXT, is_active INTEGER, sell_price REAL, sold_price REAL, sold_at TEXT,
        current_price REAL, profit_pct REAL, updated_at TEXT)""")
    c.execute("""CREATE TABLE peak_trade(id INTEGER PRIMARY KEY, holding_id INTEGER, stock_name TEXT, tx_type TEXT, price REAL,
        quantity INTEGER, total_amount REAL, profit REAL, profit_pct REAL, tx_at TEXT, strategy TEXT, source_price REAL)""")
    c.execute("INSERT INTO peak_holding VALUES(406,'031980','피에스케이홀딩스',204000,49,'peak_mirror',0,194800,194800,'2026-10-19 23:11',194800,-4.5,NULL)")
    c.execute("INSERT INTO peak_trade VALUES(1592,406,'피에스케이홀딩스','sell',194800,49,9545200,-450800,-4.5,'2026-10-19 23:11','peak_mirror',NULL)")
    common = dict(strategy="peak_mirror", initial_cash=100_000_000.0, stock_code="031980", stock_name="피에스케이홀딩스", holding_id=406, quantity=49)
    vtl.record_trade(c, side="buy", price=204000, ref_key="peak_trade:1", occurred_at="2026-10-08", **common)
    vtl.record_trade(c, side="sell", price=194800, ref_key="peak_trade:1592", occurred_at="2026-10-19 23:11", gross_profit=-450800, **common)
    yield c


def _balance(c):
    return c.execute("SELECT balance_krw FROM virtual_cash_accounts").fetchone()[0]


def test_replaces_sale_with_site_date_and_price(conn):
    before = _balance(conn)
    ops.apply_fix(conn, NOW)
    keep = 1 - vtl.SELL_COMMISSION_RATE - vtl.SELL_TAX_RATE - vtl.SLIPPAGE_RATE
    assert _balance(conn) - before == pytest.approx((179000 - 194800) * 49 * keep)
    assert conn.execute("SELECT is_active,sold_at,sell_price,sold_price,profit_pct FROM peak_holding").fetchone() \
        == (0, "2026-10-20 15:21", 179000, 179000, pytest.approx(-12.2549, abs=1e-3))
    assert conn.execute("SELECT tx_type,price,profit,tx_at FROM peak_trade ORDER BY id").fetchall() == [
        ("sell", 194800, -450800, "2026-10-19 23:11"), ("sell_cancel", 194800, 450800, NOW),
        ("sell", 179000, -1225000, "2026-10-20 15:21")]
    assert conn.execute("SELECT realized_pnl_gross FROM virtual_cash_accounts").fetchone()[0] == pytest.approx(-1225000)
    assert conn.execute("SELECT closed_at FROM virtual_position_costs").fetchone()[0] == "2026-10-20 15:21"
    assert mirror.duplicate_sell_measurement(conn)[0]["dup_by_holding_id"] == {}


def test_second_run_stops_without_change(conn):
    ops.apply_fix(conn, NOW)
    before = _balance(conn)
    with pytest.raises(SystemExit):
        ops.apply_fix(conn, NOW)
    assert _balance(conn) == before
