"""Three-row guarded_cell_apply demo used by the PostgreSQL rehearsal."""
import os
from scripts.ops.guarded_cell_apply import apply_rows

os.environ["CELL_APPLY_CONFIRM"] = "APPLY"
rows = [{"op": "INSERT", "table": "financial_data", "stock_code": code,
         "year": "2099", "quarter": "1", "is_annual": "false", "report_type": "CFS",
         "field": "revenue", "after": value, "before": "", "row_id": "",
         "source_job": "pg_rehearsal_demo"}
        for code, value in (("PGREH1", "1"), ("PGREH2", "2"), ("PGREH3", "3"))]
def main(conn):
    run_id, problems = apply_rows(conn, rows, "PGREH-DEMO")
    if problems or not run_id: raise RuntimeError(problems)
    print(f"guarded_cell_apply demo: inserted=3 run_id={run_id}")
