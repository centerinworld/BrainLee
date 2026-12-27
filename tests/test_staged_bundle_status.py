import csv
import os
import sqlite3
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts/ops/staged_bundle_status.sh"


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_status_reports_expanded_overlap_and_sqlite_preflight(tmp_path):
    db = tmp_path / "fixture.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE financial_data (id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, revenue REAL)")
    con.execute("CREATE TABLE cash_flow_data (id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, quarter INTEGER, is_annual BOOLEAN, report_type TEXT, depreciation_q REAL)")
    con.commit(); con.close()
    fields = {"op": "", "table": "", "stock_code": "", "year": "", "quarter": "", "is_annual": "", "report_type": "", "field": "", "row_id": "", "values_json": "", "after": "", "before": ""}
    a = tmp_path / "a.csv"; b = tmp_path / "b.csv"
    row = dict(fields); row.update(op="INSERT", table="financial_data", stock_code="000001", year="2026", quarter="3", is_annual="false", report_type="OFS", values_json='{"revenue": 1}')
    write_csv(a, [row])
    row2 = dict(fields); row2.update(op="INSERT", table="financial_data", stock_code="000001", year="2026", quarter="3", is_annual="false", report_type="OFS", values_json='{"revenue": 2}')
    write_csv(b, [row2])
    env = {k: v for k, v in os.environ.items() if k not in {"APPLY", "BUNDLE_CONFIRM", "OWNER_APPLY_TOKEN"}}
    env["BUNDLE_PYTHON"] = "/Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python"
    result = subprocess.run([str(SCRIPT), "--sqlite", str(db), str(a), str(b)], text=True, capture_output=True, env=env, check=True)
    assert "OVERLAP | 000001 | 2026 | 3 | false | OFS | revenue |" in result.stdout
    assert result.stdout.count("READ-ONLY preflight complete") == 2
