"""공통 손절(`_auto_hardstop_all_strategies`)은 매도대금을 가상 현금 원장에 입금해야 한다.

2026-12-27 발견: 거래 기록만 남기고 원장을 안 불러, 손절할 때마다 계좌 현금이 사라졌다
(v_gc는 투자 가능 현금 0원이 돼 매수 후보가 있어도 못 샀다)."""
import sqlite3
import sys
import types
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import virtual_trading_ledger as vtl  # noqa: E402
import routes.trend as trend  # noqa: E402


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setattr(vtl, "_SCHEMA_READY", True)
    c = sqlite3.connect(":memory:")
    c.executescript(vtl.DDL)
    c.execute("""CREATE TABLE peak_holding(id INTEGER PRIMARY KEY, stock_code TEXT, stock_name TEXT, buy_price REAL,
        quantity INTEGER, strategy TEXT, entry_date TEXT, is_active INTEGER, sell_price REAL, sold_at TEXT,
        current_price REAL, profit_pct REAL, updated_at TEXT)""")
    c.execute("""CREATE TABLE peak_trade(id INTEGER PRIMARY KEY, stock_name TEXT, tx_type TEXT, price REAL,
        quantity INTEGER, total_amount REAL, profit REAL, profit_pct REAL, tx_at TEXT, strategy TEXT)""")
    c.execute("CREATE TABLE price_history(stock_code TEXT, date TEXT, close REAL)")
    c.execute("INSERT INTO price_history VALUES('AAAAAA','2026-12-24',8000)")
    # routes.kis_trading은 import 때 DB에 붙으므로 대체 모듈을 끼운다
    fake = types.ModuleType("routes.kis_trading")
    fake.record_strategy_paper_fill = mock.Mock()
    monkeypatch.setitem(sys.modules, "routes.kis_trading", fake)
    with mock.patch.object(trend, "_stop_blocked_by_basis_break", return_value=False):
        yield c


def _hold(c, hid, strategy):
    c.execute("INSERT INTO peak_holding(id,stock_code,stock_name,buy_price,quantity,strategy,entry_date,is_active) "
              "VALUES(?,'AAAAAA','T',10000,100,?,'2026-12-01',1)", (hid, strategy))


def test_hardstop_credits_sale_proceeds(conn):
    _hold(conn, 1, "v_gc")
    vtl.record_trade(conn, strategy="v_gc", initial_cash=100_000_000.0, side="buy", stock_code="AAAAAA",
                     stock_name="T", holding_id=1, quantity=100, price=10000, ref_key="buy:1", occurred_at="2026-12-01")
    before = conn.execute("SELECT balance_krw FROM virtual_cash_accounts WHERE strategy='v_gc'").fetchone()[0]
    assert trend._auto_hardstop_all_strategies(conn) == 1
    after = conn.execute("SELECT balance_krw FROM virtual_cash_accounts WHERE strategy='v_gc'").fetchone()[0]
    assert 790_000 < after - before <= 800_000  # 80만원에서 매도 비용 차감
    ref = conn.execute("SELECT ref_key,holding_id FROM virtual_cash_ledger WHERE event_type='sell'").fetchone()
    trade_id = conn.execute("SELECT id FROM peak_trade").fetchone()[0]
    assert (ref[0], ref[1]) == (f"peak_trade:{trade_id}", 1)


def test_hardstop_leaves_accounts_without_a_ledger_buy_untouched(conn):
    _hold(conn, 2, "momentum")
    assert trend._auto_hardstop_all_strategies(conn) == 1
    assert conn.execute("SELECT COUNT(*) FROM virtual_cash_accounts").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM virtual_cash_ledger").fetchone()[0] == 0
    sys.modules["routes.kis_trading"].record_strategy_paper_fill.assert_not_called()
