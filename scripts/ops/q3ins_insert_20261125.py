"""Guarded insert-only loader for Q3INS; default is read-only."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
FIN = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")
CF = ("operating_cf", "investing_cf", "financing_cf", "capex")
CF_Q = {field: field + "_q" for field in CF}
KEY = ("stock_code", "year", "quarter", "is_annual", "report_type")
APPROVAL = "q3ins_20261125"

def load(path):
    doc = json.loads(Path(path).read_text()); rows = doc["rows"]
    assert len(rows) == 16 and sum(len(x["populated_fields"]) for x in rows) == 73
    return doc, rows

def digest(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()

def split_targets(item):
    """Return explicit (table, column, source-field) mappings for one logical row."""
    payload = item["payload"]
    fin = [("financial_data", field, field) for field in FIN if field in payload]
    cf = [("cash_flow_data", CF_Q[field], field) for field in CF if field in payload]
    assert set(item["populated_fields"]) == {
        source for _, _, source in fin + cf
    }
    assert item["table"] in {"financial_data", "cash_flow_data"}
    return fin, cf

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("input"); ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default=""); ap.add_argument("--candidate-hash", required=True); args = ap.parse_args(argv)
    _, rows = load(args.input); h = digest(rows); assert h == args.candidate_hash
    conn = connect_primary_db(timeout=60, readonly=not args.apply)
    run_id = "q3ins_" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    try:
        conn.execute("BEGIN"); checked = []; existing = []
        for item in rows:
            k, p = item["key"], item["payload"]
            fin_targets, cf_targets = split_targets(item)
            for target, column, source_field in fin_targets + cf_targets:
                q = f"SELECT id FROM {target} WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND report_type=? LIMIT 1"
                found = conn.execute(q, tuple(k[x] for x in KEY)).fetchone()
                if found:
                    got = conn.execute(f"SELECT {column} FROM {target} WHERE id=?", (found[0],)).fetchone()[0]
                    if got is None and not args.apply:
                        existing.append((target, column, k))
                    else:
                        assert got is not None and float(got) == float(p[source_field]), (target, column, k)
            # Empty-source rows still need an insert-only ledger row.
            for target, targets in (("financial_data", fin_targets), ("cash_flow_data", cf_targets)):
                if targets or (target == item["table"] and not fin_targets and not cf_targets):
                    q = f"SELECT id FROM {target} WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND report_type=? LIMIT 1"
                    found = conn.execute(q, tuple(k[x] for x in KEY)).fetchone()
                    if not found:
                        checked.append((item, target, tuple(targets)))
        if not args.apply:
            conn.rollback(); print(json.dumps({"mode":"dry-run","rows":16,"cells":73,"rollback":True,"db_writes":0,"candidate_hash":h,"existing_null_targets":len(existing)})); return 0
        assert args.approval_ref == APPROVAL
        for table in ("financial_data", "cash_flow_data"):
            conn.execute(f"CREATE TABLE IF NOT EXISTS q3ins_backup_20261125_{table} AS SELECT * FROM {table} WHERE 1=0")
        inserted = []
        # Keep these as separate named blocks: a cash-flow row must never inherit
        # the financial_data target from the preceding logical row.
        for item, target_table, targets in checked:
            if target_table != "financial_data":
                continue
            k, p = item["key"], item["payload"]
            columns = [column for _, column, _ in targets]
            sources = [source for _, _, source in targets]
            cols = list(KEY) + ["data_source"] + columns
            vals = [k[x] for x in KEY] + [p.get("data_source")] + [p[source] for source in sources]
            conn.execute(f"INSERT INTO financial_data ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", vals)
            rid = conn.execute("SELECT id FROM financial_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND report_type=? ORDER BY id DESC LIMIT 1", tuple(k[x] for x in KEY)).fetchone()[0]
            conn.execute("INSERT INTO q3ins_backup_20261125_financial_data SELECT * FROM financial_data WHERE id=?", (rid,))
            for column, source in zip(columns, sources):
                conn.execute("INSERT INTO financial_fix_log (fixed_at,row_id,stock_code,year,quarter,is_annual,report_type,field_name,old_value,new_value,fix_rule,source,run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (datetime.now(timezone.utc).isoformat(), rid, k["stock_code"], k["year"], k["quarter"], k["is_annual"], k["report_type"], "financial_data." + column, None, p[source], "Q3INS insert-only", p.get("data_source"), run_id))
            inserted.append(("financial_data", rid, item, targets))
        for item, target_table, targets in checked:
            if target_table != "cash_flow_data":
                continue
            k, p = item["key"], item["payload"]
            columns = [column for _, column, _ in targets]
            sources = [source for _, _, source in targets]
            cols = list(KEY) + ["data_source"] + columns
            vals = [k[x] for x in KEY] + [p.get("data_source")] + [p[source] for source in sources]
            conn.execute(f"INSERT INTO cash_flow_data ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})", vals)
            rid = conn.execute("SELECT id FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND report_type=? ORDER BY id DESC LIMIT 1", tuple(k[x] for x in KEY)).fetchone()[0]
            conn.execute("INSERT INTO q3ins_backup_20261125_cash_flow_data SELECT * FROM cash_flow_data WHERE id=?", (rid,))
            for column, source in zip(columns, sources):
                conn.execute("INSERT INTO financial_fix_log (fixed_at,row_id,stock_code,year,quarter,is_annual,report_type,field_name,old_value,new_value,fix_rule,source,run_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (datetime.now(timezone.utc).isoformat(), rid, k["stock_code"], k["year"], k["quarter"], k["is_annual"], k["report_type"], "cash_flow_data." + column, None, p[source], "Q3INS insert-only", p.get("data_source"), run_id))
            inserted.append(("cash_flow_data", rid, item, targets))
        for table, rid, item, targets in inserted:
            for _, column, source in targets:
                got = conn.execute(f"SELECT {column} FROM {table} WHERE id=?", (rid,)).fetchone()[0]
                assert got is not None and float(got) == float(item["payload"][source]), (table, column, item["key"])
        conn.commit(); print(json.dumps({"mode":"apply","rows":len(inserted),"cells":73,"db_writes":len(inserted),"readback":"PASS","run_id":run_id})); return 0
    except Exception:
        conn.rollback(); raise
    finally:
        conn.close()

if __name__ == "__main__":
    raise SystemExit(main())
