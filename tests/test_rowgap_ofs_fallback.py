import sqlite3

import pandas as pd

import collect_dart_financial_batch as mod


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE financial_data (
        id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
        is_annual INTEGER, report_type TEXT, data_source TEXT,
        revenue REAL, operating_profit REAL, net_income REAL,
        total_assets REAL, total_liabilities REAL, total_equity REAL,
        capital_stock REAL, eps REAL, bps REAL
    )""")
    return conn


def _setup(monkeypatch, parsed):
    monkeypatch.setattr(mod, "_latest_quarter", lambda: (2025, 4))
    monkeypatch.setattr(mod, "_get_shares", lambda conn, code: None)
    monkeypatch.setattr(mod, "_parse_finstate", parsed)
    monkeypatch.setattr(mod, "_calc_eps_bps", lambda values, shares: values)
    monkeypatch.setattr(mod, "RATE_SEC", 0)


def _parsed(df):
    return {"revenue": 10 if df.iloc[0, 0] == "CFS" else 20,
            "operating_profit": None, "net_income": None,
            "total_assets": None, "total_liabilities": None,
            "total_equity": None, "capital_stock": None,
            "eps": None, "bps": None}


def test_cfs_only_uses_one_call(monkeypatch):
    conn = _db(); _setup(monkeypatch, _parsed); calls = []
    class Dart:
        def finstate_all(self, *args, fs_div):
            calls.append(fs_div); return pd.DataFrame({"x": [fs_div]})
    assert mod.collect_one(Dart(), conn, "000001", 1, True, False) == 1
    assert calls == ["CFS"]


def test_cfs_empty_falls_back_to_ofs(monkeypatch):
    conn = _db(); _setup(monkeypatch, _parsed); calls = []
    class Dart:
        def finstate_all(self, *args, fs_div):
            calls.append(fs_div)
            return pd.DataFrame() if fs_div == "CFS" else pd.DataFrame({"x": [fs_div]})
    assert mod.collect_one(Dart(), conn, "000001", 1, True, False) == 1
    assert calls == ["CFS", "OFS"]


def test_targeted_cfs_and_ofs(monkeypatch):
    conn = _db(); _setup(monkeypatch, _parsed); calls = []
    class Dart:
        def finstate_all(self, *args, fs_div):
            calls.append(fs_div); return pd.DataFrame({"x": [fs_div]})
    assert mod.collect_one(Dart(), conn, "000001", 1, True, False, {"000001"}) == 2
    assert calls == ["CFS", "OFS"]


def test_existing_cfs_missing_ofs_inserts_ofs(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE financial_data (
        id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
        is_annual INTEGER, report_type TEXT, data_source TEXT,
        revenue REAL, operating_profit REAL, net_income REAL,
        total_assets REAL, total_liabilities REAL, total_equity REAL,
        capital_stock REAL, eps REAL, bps REAL
    )""")
    conn.execute("""INSERT INTO financial_data
        (stock_code, year, quarter, is_annual, report_type, data_source)
        VALUES ('000001', 2025, 4, 1, 'CFS', 'dart')""")
    conn.commit()

    class Dart:
        def __init__(self):
            self.calls = []

        def finstate_all(self, code, year, rprt_code, fs_div):
            self.calls.append(fs_div)
            if fs_div == "CFS":
                return pd.DataFrame()
            return pd.DataFrame({"ok": [1]})

    dart = Dart()
    monkeypatch.setattr(mod, "_latest_quarter", lambda: (2025, 4))
    monkeypatch.setattr(mod, "_get_shares", lambda conn, code: None)
    monkeypatch.setattr(mod, "_parse_finstate", lambda df: {
        "revenue": 1, "operating_profit": 1, "net_income": 1,
        "total_assets": 1, "total_liabilities": 1, "total_equity": 1,
        "capital_stock": 1, "eps": 1, "bps": 1,
    })
    monkeypatch.setattr(mod, "_calc_eps_bps", lambda values, shares: values)
    monkeypatch.setattr(mod, "RATE_SEC", 0)

    assert mod.collect_one(dart, conn, "000001", 1, True, False) == 1
    assert dart.calls == ["OFS"]
    assert conn.execute(
        "SELECT report_type FROM financial_data WHERE report_type='OFS'"
    ).fetchone()[0] == "OFS"


def test_overwrite_updates_only_conflicting_report_type(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE financial_data (
        id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
        is_annual INTEGER, report_type TEXT, data_source TEXT,
        revenue REAL, operating_profit REAL, net_income REAL,
        total_assets REAL, total_liabilities REAL, total_equity REAL,
        capital_stock REAL, eps REAL, bps REAL
    )""")
    conn.executemany("""INSERT INTO financial_data
        (stock_code, year, quarter, is_annual, report_type, data_source,
         revenue, net_income)
        VALUES ('000001', 2025, 4, 1, ?, 'dart', ?, ?)""",
        [("CFS", 10, 100), ("OFS", 20, 200)])
    conn.commit()

    class Dart:
        def finstate_all(self, code, year, rprt_code, fs_div):
            return pd.DataFrame({"ok": [fs_div]})

    monkeypatch.setattr(mod, "_latest_quarter", lambda: (2025, 4))
    monkeypatch.setattr(mod, "_get_shares", lambda conn, code: None)
    monkeypatch.setattr(mod, "_parse_finstate", lambda df: {
        "revenue": 111 if df.iloc[0, 0] == "CFS" else 222,
        "operating_profit": None, "net_income": None,
        "total_assets": None, "total_liabilities": None, "total_equity": None,
        "capital_stock": None, "eps": None, "bps": None,
    })
    monkeypatch.setattr(mod, "_calc_eps_bps", lambda values, shares: values)
    monkeypatch.setattr(mod, "RATE_SEC", 0)

    assert mod.collect_one(Dart(), conn, "000001", 1, True, True) == 2
    assert conn.execute("SELECT COUNT(*) FROM financial_data").fetchone()[0] == 2
    assert conn.execute(
        "SELECT report_type, revenue FROM financial_data ORDER BY report_type"
    ).fetchall() == [("CFS", 111), ("OFS", 222)]


def test_overwrite_does_not_touch_non_dart_row(monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.execute("""CREATE TABLE financial_data (
        id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER,
        is_annual INTEGER, report_type TEXT, data_source TEXT,
        revenue REAL, operating_profit REAL, net_income REAL,
        total_assets REAL, total_liabilities REAL, total_equity REAL,
        capital_stock REAL, eps REAL, bps REAL
    )""")
    conn.execute("""INSERT INTO financial_data
        (stock_code, year, quarter, is_annual, report_type, data_source, revenue)
        VALUES ('000001', 2025, 4, 1, 'CFS', 'other', 10)""")
    conn.commit()

    class Dart:
        def finstate_all(self, code, year, rprt_code, fs_div):
            return pd.DataFrame({"ok": [fs_div]})

    monkeypatch.setattr(mod, "_latest_quarter", lambda: (2025, 4))
    monkeypatch.setattr(mod, "_get_shares", lambda conn, code: None)
    monkeypatch.setattr(mod, "_parse_finstate", lambda df: {
        "revenue": 999, "operating_profit": None, "net_income": None,
        "total_assets": None, "total_liabilities": None, "total_equity": None,
        "capital_stock": None, "eps": None, "bps": None,
    })
    monkeypatch.setattr(mod, "_calc_eps_bps", lambda values, shares: values)
    monkeypatch.setattr(mod, "RATE_SEC", 0)

    assert mod.collect_one(Dart(), conn, "000001", 1, True, True) == 0
    assert conn.execute(
        "SELECT data_source, revenue FROM financial_data WHERE data_source='other'"
    ).fetchone() == ("other", 10)
