import sqlite3

# MIGFIX regression coverage remains scoped to the canonical migration contract.

from scripts.migrations.dedup_dart_major_holders_20261125 import dry_run
from routes import insider


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("""CREATE TABLE dart_major_holders (
        id INTEGER PRIMARY KEY, rcept_no TEXT, rcept_dt TEXT, stock_code TEXT,
        corp_code TEXT, corp_name TEXT, repror TEXT, stkqy INTEGER, stkrt REAL,
        ctr_stkqy INTEGER, ctr_stkrt REAL, report_tp TEXT, stk_diff INTEGER,
        rt_diff REAL, raw_json TEXT, created_at TEXT)""")
    return conn


def test_migration_dry_run_counts_exact_groups_and_top10():
    conn = _db()
    values = ("001270", "20261016000496", "김중건", 10, 1.0, 9, .9, "보고", 1, .1)
    for _ in range(3):
        conn.execute("INSERT INTO dart_major_holders(stock_code,rcept_no,repror,stkqy,stkrt,ctr_stkqy,ctr_stkrt,report_tp,stk_diff,rt_diff) VALUES (?,?,?,?,?,?,?,?,?,?)", values)
    conn.commit()
    result = dry_run(conn)
    assert result["rows_before"] == 3
    assert result["duplicate_groups"] == 1
    assert result["rows_after"] == 1
    assert result["top_10_stocks"] == [{"stock_code": "001270", "removable_rows": 2}]


def test_collector_insert_is_conflict_ignore():
    source = open("collectors/dart_insider_collector.py", encoding="utf-8").read()
    assert "INSERT INTO dart_major_holders" in source
    assert "ON CONFLICT DO NOTHING" in source
    assert "INSERT OR REPLACE INTO dart_major_holders" not in source


def test_top10_sql_has_no_duplicate_stock_code_projection():
    source = open("scripts/migrations/dedup_dart_major_holders_20261125.py", encoding="utf-8").read()
    assert "SELECT grouped.stock_code" in source
    assert "SELECT stock_code, {KEY_SQL}" not in source


def test_major_route_dedups_history_before_migration(monkeypatch):
    conn = _db()
    values = ("001270", "20261016000496", "김중건", 10, 1.0, 9, .9, "보고", 1, .1)
    for _ in range(3):
        conn.execute("INSERT INTO dart_major_holders(stock_code,rcept_no,repror,stkqy,stkrt,ctr_stkqy,ctr_stkrt,report_tp,stk_diff,rt_diff) VALUES (?,?,?,?,?,?,?,?,?,?)", values)
    conn.commit()
    monkeypatch.setattr(insider, "_conn", lambda: conn)
    result = insider.major_holders("001270", 50)
    assert len(result["history"]) == 1
    assert result["history"][0]["rcept_no"] == "20261016000496"
