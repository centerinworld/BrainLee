import sqlite3

from collect_dart_cashflow_batch import _upsert_cashflow_row

def test_cashflow_writer_uses_report_type_in_lookup_and_insert(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE cash_flow_data (id INTEGER PRIMARY KEY, stock_code, year, quarter, is_annual, report_type, operating_cf, investing_cf, financing_cf, capex, cash_end, depreciation, data_source)")
    monkeypatch.setattr("collect_dart_cashflow_batch.gate_cashflow_row", lambda *a, **k: (True, a[1], "ok"))
    assert _upsert_cashflow_row(db, "000001", 2025, 3, 0, {"operating_cf": 1}, "dart") == 1
    assert db.execute("SELECT report_type FROM cash_flow_data").fetchone() == ("CFS",)
    assert _upsert_cashflow_row(db, "000001", 2025, 3, 0, {"operating_cf": 2}, "dart") == 1
    assert db.execute("SELECT count(*) FROM cash_flow_data").fetchone() == (1,)
