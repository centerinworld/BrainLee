import importlib.util
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "tb_alert", Path(__file__).resolve().parents[1] / "scripts" / "tenbagger_trigger_alert.py")
tb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tb)


def _day(n):
    return datetime.now() - timedelta(days=n)


def test_credit_drop_compares_first_and_last_row_inside_window():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE kiwoom_credit_balance(stock_code, dt, credit_ratio)")
    c.execute("CREATE TABLE stock_universe(stock_code, stock_name)")
    c.execute("INSERT INTO stock_universe VALUES('000001','A')")
    for ago, ratio in ((40, 9.0), (4, 5.0), (3, 4.0), (1, 2.0)):
        c.execute("INSERT INTO kiwoom_credit_balance VALUES('000001',?,?)",
                  (_day(ago).strftime("%Y%m%d"), ratio))
    rows = tb.check_credit_drop(c)
    assert [(r["prev_ratio"], r["curr_ratio"]) for r in rows] == [(5.0, 2.0)]


def test_inst_consecutive_scan_has_lower_date_bound():
    class Conn:
        def execute(self, sql, params):
            self.sql, self.params = sql, params
            return type("R", (), {"fetchall": lambda s: []})()

    c = Conn()
    tb.check_inst_consecutive(c)
    assert "date >= ? AND date <= ?" in c.sql
    assert c.params[0] == _day(31).strftime("%Y-%m-%d")
