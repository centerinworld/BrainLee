import sqlite3

from ledger_reader import read_financials, read_financial_rows

def test_reader_uses_ledger_and_cfs_order(monkeypatch):
    class C:
        def execute(self, sql, args):
            assert "financial_data" in sql and "report_type='CFS'" in sql
            assert "is_annual=true" in sql
            class R:
                def fetchall(self): return ["ok"]
            return R()
    assert read_financials(C(), "005930", 2025, annual=True) == ["ok"]


def test_full_reader_uses_first_duplicate_in_real_selection_order():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE financial_data (id INTEGER, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, revenue REAL, operating_profit REAL, net_income REAL, total_assets REAL, total_liabilities REAL, total_equity REAL, depreciation_amortization REAL)")
    conn.executemany("INSERT INTO financial_data VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        (1, "035460", 2026, 1, 0, "CFS", 100, 1, 2, 3, 4, 5, 6),
        (2, "035460", 2026, 1, 0, "CFS", 200, 1, 2, 3, 4, 5, 6),
    ])
    rows = read_financial_rows(conn)
    assert rows[0][0] == 2
    assert rows[0][6] == 200


def test_full_reader_empty_history_executes_cleanly():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE financial_data (id INTEGER, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, revenue REAL, operating_profit REAL, net_income REAL, total_assets REAL, total_liabilities REAL, total_equity REAL, depreciation_amortization REAL)")
    assert read_financial_rows(conn) == []
