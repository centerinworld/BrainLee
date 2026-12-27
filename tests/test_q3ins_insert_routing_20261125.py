import hashlib
import json
import sqlite3
from pathlib import Path

from scripts.ops import q3ins_insert_20261125 as mod

class KeepOpen:
    def __init__(self, conn):
        self.conn = conn
    def __getattr__(self, name):
        return getattr(self.conn, name)
    def close(self):
        pass


def test_q3ins_split_values_land_in_their_own_tables(monkeypatch):
    input_path = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120/Q3IDX/row_insert_inputs_q3idx.json")
    doc = json.loads(input_path.read_text())
    rows = doc["rows"]
    conn = sqlite3.connect(":memory:")
    common = "id INTEGER PRIMARY KEY AUTOINCREMENT, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, data_source TEXT"
    conn.execute(f"CREATE TABLE financial_data ({common}, revenue REAL, operating_profit REAL, net_income REAL, total_assets REAL, total_liabilities REAL, total_equity REAL)")
    conn.execute(f"CREATE TABLE cash_flow_data ({common}, operating_cf REAL, investing_cf REAL, financing_cf REAL, capex REAL, operating_cf_q REAL, investing_cf_q REAL, financing_cf_q REAL, capex_q REAL)")
    conn.execute("CREATE TABLE financial_fix_log (fixed_at TEXT, row_id INTEGER, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, field_name TEXT, old_value REAL, new_value REAL, fix_rule TEXT, source TEXT, run_id TEXT)")
    monkeypatch.setattr(mod, "connect_primary_db", lambda **kwargs: KeepOpen(conn))
    candidate_hash = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    assert mod.main([str(input_path), "--apply", "--approval-ref", mod.APPROVAL, "--candidate-hash", candidate_hash]) == 0

    cf_rows = conn.execute("SELECT stock_code, report_type, operating_cf_q, investing_cf_q, financing_cf_q, capex_q FROM cash_flow_data").fetchall()
    assert len(cf_rows) == 16
    expected_cf = {}
    for item in rows:
        key = (item["key"]["stock_code"], item["key"]["report_type"])
        expected_cf[key] = {source + "_q": item["payload"][source] for _, _, source in mod.split_targets(item)[1]}
    for row in cf_rows:
        expected = expected_cf[(row[0], row[1])]
        for column, value in zip(("operating_cf_q", "investing_cf_q", "financing_cf_q", "capex_q"), row[2:]):
            if column in expected:
                assert value == expected[column]
    # Six rows have financial_data targets.  The seventh key, 241560 OFS, is
    # an empty-source cash-flow row and must not be misrouted to financial_data.
    assert conn.execute("SELECT COUNT(*) FROM financial_data").fetchone()[0] == 6
    assert conn.execute("SELECT COUNT(*) FROM financial_data WHERE stock_code='241560'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM cash_flow_data WHERE stock_code='241560'").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM financial_fix_log WHERE field_name LIKE 'financial_data.operating_cf%'").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM financial_fix_log WHERE field_name LIKE 'cash_flow_data.%_q'").fetchone()[0] == 57
