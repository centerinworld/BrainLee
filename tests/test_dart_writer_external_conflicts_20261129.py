import sqlite3

import pandas as pd

import collect_dart_financial_batch as mod


def _db(data_source="external"):
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE financial_data (
        id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
        is_annual INTEGER, report_type TEXT, data_source TEXT,
        revenue REAL, operating_profit REAL, net_income REAL,
        total_assets REAL, total_liabilities REAL, total_equity REAL,
        capital_stock REAL, eps REAL, bps REAL,
        UNIQUE(stock_code, year, quarter, is_annual, report_type)
    )""")
    conn.execute("""INSERT INTO financial_data
        (stock_code, year, quarter, is_annual, report_type, data_source, revenue)
        VALUES ('005830', 2025, 4, 1, 'CFS', ?, 1000000)""", (data_source,))
    return conn


def _setup(monkeypatch):
    monkeypatch.setattr(mod, "_latest_quarter", lambda: (2025, 4))
    monkeypatch.setattr(mod, "_get_shares", lambda conn, code: None)
    monkeypatch.setattr(mod, "RATE_SEC", 0)
    monkeypatch.setattr(mod, "_parse_finstate", lambda df: {
        "revenue": 5000000, "operating_profit": None, "net_income": None,
        "total_assets": None, "total_liabilities": None, "total_equity": None,
        "capital_stock": None, "eps": None, "bps": None,
    })
    monkeypatch.setattr(mod, "_calc_eps_bps", lambda values, shares: values)


class _Dart:
    def finstate_all(self, *args, **kwargs):
        return pd.DataFrame({"ok": [1]})


def test_external_conflict_skips_without_insert_or_update(monkeypatch, caplog):
    _setup(monkeypatch)
    conn = _db()
    assert mod.collect_one(_Dart(), conn, "005830", 1, True, True) == 0
    assert conn.execute("SELECT COUNT(*) FROM financial_data").fetchone() == (1,)
    assert conn.execute("SELECT revenue FROM financial_data").fetchone() == (1000000,)
    assert "revenue" in caplog.text


def test_dart_row_is_updated(monkeypatch):
    _setup(monkeypatch)
    conn = _db("dart")
    assert mod.collect_one(_Dart(), conn, "005830", 1, True, True) == 2
    assert conn.execute("SELECT revenue FROM financial_data").fetchone() == (5000000,)


def test_zero_rowcount_update_is_not_saved(monkeypatch):
    _setup(monkeypatch)
    conn = _db("dart")

    class ZeroUpdateConn:
        def execute(self, sql, params=()):
            if sql.lstrip().upper().startswith("UPDATE FINANCIAL_DATA"):
                return conn.execute(sql, (*params[:-1], "__missing__"))
            return conn.execute(sql, params)

        def commit(self):
            return conn.commit()

    assert mod.collect_one(_Dart(), ZeroUpdateConn(), "005830", 1, True, True) == 1
    assert conn.execute("SELECT revenue FROM financial_data WHERE report_type='CFS'").fetchone() == (1000000,)
