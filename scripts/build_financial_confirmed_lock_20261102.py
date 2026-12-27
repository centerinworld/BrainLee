"""Build confirmed-cell lock candidates; read-only by default (no DB writes)."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from db_compat import connect_primary_db

FIELDS = ("revenue", "operating_profit", "net_income", "total_equity")
SQL = """SELECT stock_code, year, quarter, report_type, field, db_value, fnguide_value,
                  COALESCE(run_id::text, 'financial_field_verification') AS verified_run_id
           FROM financial_field_verification
           WHERE status LIKE '확정%%' AND field = ANY(%s)
             AND db_value IS NOT NULL AND fnguide_value IS NOT NULL"""

def main():
    p=argparse.ArgumentParser(); p.add_argument('--output', default='research_outputs/financial_confirmed_lock_20261102_dry_run.json'); a=p.parse_args()
    with connect_primary_db(readonly=True, timeout=120) as c:
        rows=c.execute(SQL,(list(FIELDS),)).fetchall()
    out={"dry_run":True,"db_writes":0,"lock_cells":len(rows),"fields":{f:sum(r['field']==f for r in rows) for f in FIELDS},"source":"financial_field_verification"}
    Path(a.output).parent.mkdir(parents=True, exist_ok=True); Path(a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(out,ensure_ascii=False))
if __name__ == '__main__': main()
