import sqlite3

from scripts.ops.guarded_cell_apply import apply_rows, preflight, readback_run, rollback


def test_guarded_update_uses_old_value_and_rolls_back(monkeypatch):
    monkeypatch.setenv("CELL_APPLY_CONFIRM", "APPLY")
    monkeypatch.setenv("OWNER_APPLY_TOKEN", "YES-" + __import__("datetime").date.today().strftime("%Y%m%d"))
    c = sqlite3.connect(":memory:")
    c.execute("create table financial_data(id integer primary key, stock_code text, year int, quarter int, is_annual int, report_type text, depreciation numeric)")
    c.execute("insert into financial_data values(7,'900250',2023,0,1,'CFS',14085000000.0)")
    raw = [{"op": "UPDATE_GUARDED", "table": "financial_data", "row_id": "7", "field": "depreciation", "before": "14085000000.0", "after": "8907148.0"}]
    _, problems, _ = preflight(c, raw)
    assert problems == []
    run, problems = apply_rows(c, raw, "DNAOVER1")
    assert run and problems == []
    assert c.execute("select depreciation from financial_data where id=7").fetchone()[0] == 8907148
    assert readback_run(c, raw, run) == []
    assert rollback(c, run) == 1
    assert c.execute("select depreciation from financial_data where id=7").fetchone()[0] == 14085000000


def test_guarded_update_rejects_changed_old_value(monkeypatch):
    monkeypatch.setenv("CELL_APPLY_CONFIRM", "APPLY")
    monkeypatch.setenv("OWNER_APPLY_TOKEN", "YES-" + __import__("datetime").date.today().strftime("%Y%m%d"))
    c = sqlite3.connect(":memory:")
    c.execute("create table financial_data(id integer primary key, stock_code text, year int, quarter int, is_annual int, report_type text, depreciation numeric)")
    c.execute("insert into financial_data values(7,'900250',2023,0,1,'CFS',99)")
    raw = [{"op": "UPDATE_GUARDED", "table": "financial_data", "row_id": "7", "field": "depreciation", "before": "14085000000.0", "after": "8907148.0"}]
    _, problems, _ = preflight(c, raw)
    assert any("old-value mismatch" in p for p in problems)
