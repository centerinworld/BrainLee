import os, sqlite3
from scripts.ops.guarded_cell_apply import apply_rows, readback_run

def db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE financial_data (id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, revenue NUMERIC)")
    c.execute("CREATE TABLE guarded_cell_backup (run_id TEXT, table_name TEXT, row_id TEXT, row_json TEXT, backed_up_at TEXT)")
    c.execute("CREATE TABLE data_fix_log (run_id TEXT, approval_ref TEXT, source_job TEXT, fixed_at TEXT, fix_rule TEXT)")
    c.executemany("INSERT INTO financial_data VALUES (?,?,?,?,?,?,?)", [(1,"000001",2019,None,1,"CFS",10),(2,"000001",2019,None,1,"CFS",10)])
    return c

def test_guarded_delete_and_normalize_roll_back(monkeypatch):
    monkeypatch.setenv("OWNER_APPLY_TOKEN", "YES-" + __import__("datetime").date.today().strftime("%Y%m%d"))
    monkeypatch.setenv("CELL_APPLY_CONFIRM", "APPLY")
    c = db(); rows = [
        {"op":"UPDATE_NULL_ONLY","table":"financial_data","field":"quarter","row_id":"1","before":"","after":"4"},
        {"op":"DELETE_GUARDED","table":"financial_data","field":"*","row_id":"2","before":"","after":""},
    ]
    run, problems = apply_rows(c, rows, "test")
    assert not problems and c.execute("SELECT quarter FROM financial_data WHERE id=1").fetchone()[0] == 4
    assert c.execute("SELECT count(*) FROM financial_data").fetchone()[0] == 1
    assert readback_run(c, rows, run) == []
    from scripts.ops.guarded_cell_apply import rollback
    assert rollback(c, run) == 2
    assert c.execute("SELECT count(*) FROM financial_data").fetchone()[0] == 2
    assert c.execute("SELECT quarter FROM financial_data WHERE id=1").fetchone()[0] is None

def test_delete_is_named_in_fix_rule(monkeypatch):
    monkeypatch.setenv("OWNER_APPLY_TOKEN", "YES-" + __import__("datetime").date.today().strftime("%Y%m%d"))
    monkeypatch.setenv("CELL_APPLY_CONFIRM", "APPLY")
    c = db(); rows = [{"op":"DELETE_GUARDED","table":"financial_data","field":"*","row_id":"2","before":"","after":"","source_job":"DUPKEY3"}]
    run, problems = apply_rows(c, rows, "test")
    assert not problems
    assert c.execute("SELECT fix_rule FROM data_fix_log WHERE run_id=?", (run,)).fetchone()[0] == "NULL-only/insert/delete"
