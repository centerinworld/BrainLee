#!/usr/bin/env python3
"""Real PostgreSQL rehearsal using TEMP LIKE-shadows; always rolls back."""
import csv, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.ops.guarded_cell_apply import connect, apply_rows, readback, column_types, expand

def main(csv_path):
    with open(csv_path, newline="") as f: rows = expand(list(csv.DictReader(f)))
    dsn = os.environ.get("POSTGRES_DATABASE_URL", "").replace("postgresql+psycopg://", "postgresql://", 1)
    conn = connect(dsn)
    try:
        conn.execute("BEGIN TRANSACTION READ WRITE")
        conn.execute("SET LOCAL search_path = pg_temp, public")
        conn.execute("CREATE TEMP TABLE financial_data (LIKE public.financial_data INCLUDING ALL)")
        conn.execute("CREATE TEMP TABLE guarded_cell_backup (LIKE public.guarded_cell_backup INCLUDING ALL)")
        conn.execute("CREATE TEMP TABLE data_fix_log (LIKE public.data_fix_log INCLUDING ALL)")
        ids = [int(r["row_id"]) for r in rows]
        conn.execute("INSERT INTO financial_data SELECT * FROM public.financial_data WHERE id = ANY(%s)", (ids,))
        os.environ["OWNER_APPLY_TOKEN"] = "YES-" + __import__("datetime").date.today().strftime("%Y%m%d")
        os.environ["CELL_APPLY_CONFIRM"] = "APPLY"
        run, problems = apply_rows(conn, rows, "DUPKEY2-rehearsal", commit=False)
        if problems: raise SystemExit(f"preflight problems: {problems}")
        mismatches = readback(conn, rows, column_types(conn, {"financial_data"}))
        remaining = conn.execute("SELECT count(*) FROM financial_data WHERE quarter IS NULL AND is_annual AND report_type='CFS'").fetchone()[0]
        fixed = conn.execute("SELECT count(*) FROM financial_data WHERE quarter=4 AND is_annual AND report_type='CFS' AND id = ANY(%s)", (ids,)).fetchone()[0]
        logged = conn.execute("SELECT count(*) FROM data_fix_log WHERE run_id=%s", (run,)).fetchone()[0]
        print(f"REHEARSAL run_id={run} rows={len(rows)} fixed_quarter4={fixed} remaining_null_in_shadow={remaining} log_rows={logged} mismatches={mismatches}")
        print("REHEARSAL ROLLBACK")
        conn.rollback()
    finally:
        conn.close()
if __name__ == "__main__": main(sys.argv[1])
