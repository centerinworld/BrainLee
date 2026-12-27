#!/usr/bin/env python3
"""B-23a CapEx applier; dry-run by default, never changes the ledger in dry-run."""
from __future__ import annotations
import argparse, hashlib, json, uuid, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
INPUT = ROOT / "research_outputs/sessionB_capex_v23_20261106.json"
BACKUP = "cash_flow_data_backup_capex_v23_20261106"
APPROVAL = "agent_consensus_20261106_capex_dart_20261106_v23a"
EXPECTED_HASH = "95cfe523fbf9dc6dc2a9e679b5af46a72247c55106dfb78114c35dc8e52b6f70"

def file_sha(path=INPUT): return hashlib.sha256(path.read_bytes()).hexdigest()
def candidate_sha(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
def null_equal(a,b): return a is None and b is None or a == b
def verify_before(actual, expected):
    if not null_equal(actual, expected): raise AssertionError(f"DRIFT actual={actual!r} expected={expected!r}")
def verify_rowcount(actual, expected, label):
    if int(actual) != int(expected): raise AssertionError(f"{label}:{actual}!={expected}")
def load_input():
    doc=json.loads(INPUT.read_text(encoding="utf-8")); rows=doc["candidates"]
    assert doc["candidate_hash"] == EXPECTED_HASH, (doc["candidate_hash"], EXPECTED_HASH)
    assert len(rows)==32
    assert all(x.get("row_id") is not None and x.get("field") in ("capex","capex_q") for x in rows)
    return doc, rows, file_sha()
def ledger_hash(c, exclude_ids=()):
    vals=[]
    excluded=set(int(x) for x in exclude_ids)
    for table,cols in (("financial_data","id,stock_code,year,quarter,report_type,revenue,operating_profit,net_income,total_assets,total_liabilities,total_equity"),("cash_flow_data","id,stock_code,year,quarter,report_type,operating_cf,investing_cf,financing_cf,operating_cf_q,investing_cf_q,financing_cf_q,capex,capex_q")):
        for r in c.execute(f"SELECT {cols} FROM {table} ORDER BY id").fetchall():
            if int(r[0]) not in excluded: vals.append([table,*[str(v) if v is not None else None for v in r]])
    return hashlib.sha256(json.dumps(vals,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def run(apply=False, approval_ref=None, connection=None):
    if apply and approval_ref != APPROVAL: raise SystemExit(f"approval_ref_required:{APPROVAL}")
    doc, rows, input_sha = load_input(); c=connection or connect_primary_db(readonly=False,timeout=900); locked=False
    began=False
    try:
        acquire_global_write_lock(c); locked=True; c.execute("BEGIN"); began=True
        ids=[int(x["row_id"]) for x in rows]
        before_hash=ledger_hash(c, ids); backup=BACKUP if apply else "tmp_capex_v23_backup"
        if apply:
            if c.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s",(BACKUP,)).fetchone(): raise RuntimeError(f"backup_exists:{BACKUP}")
            c.execute(f"CREATE TABLE {BACKUP} (LIKE cash_flow_data INCLUDING ALL)")
        else: c.execute(f"CREATE TEMP TABLE {backup} (LIKE cash_flow_data INCLUDING ALL)")
        ph=",".join(["%s"]*len(ids))
        c.execute(f"INSERT INTO {backup} SELECT * FROM cash_flow_data WHERE id IN ({ph})",ids)
        backup_count=c.execute(f"SELECT count(*) FROM {backup}").fetchone()[0]; verify_rowcount(backup_count,32,"backup_rows")
        old=[]
        for x in rows:
            field=x["field"]; cur=c.execute(f"SELECT {field} FROM cash_flow_data WHERE id=%s",(int(x["row_id"]),)).fetchone()
            if cur is None: raise AssertionError(f"missing_row:{x['row_id']}")
            verify_before(cur[0],x.get("before")); old.append((x,cur[0]))
        changed=0
        for x,_ in old:
            changed += c.execute(f"UPDATE cash_flow_data SET {x['field']}=%s WHERE id=%s",(x.get("after"),int(x["row_id"]))).rowcount
        verify_rowcount(changed,32,"update_rows")
        for x,_ in old:
            got=c.execute(f"SELECT {x['field']} FROM cash_flow_data WHERE id=%s",(int(x["row_id"]),)).fetchone()[0]; verify_before(got,x.get("after"))
        run_id="capex_dart_v23a_20261106_"+uuid.uuid4().hex[:10]; now=datetime.now(timezone.utc).isoformat()
        for x,b in old:
            evidence=json.dumps({'rcept_nos':x.get('rcept_nos'),'formula':x.get('formula'),'approval_ref':approval_ref or 'DRY_RUN'},ensure_ascii=False)
            c.execute("""INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(now,'cash_flow_data',f"id={x['row_id']} field={x['field']}",1,'DART capex_ppe B-23a',json.dumps({'before':b}),json.dumps({'after':x.get('after'),'evidence':evidence}),f"dart_capex_ppe; approval_ref={approval_ref or 'DRY_RUN'}; backup_table={backup}",run_id))
        after_hash=ledger_hash(c, ids); assert before_hash == after_hash, "ledger_hash_changed_outside_target"
        result={'run_id':run_id,'mode':'apply' if apply else 'dry-run','approval_ref':approval_ref,'input_sha256':input_sha,'candidate_hash':doc['candidate_hash'],'targets':32,'backup_table':backup,'backup_rows':backup_count,'updated_rows':changed,'readback_rows':32,'data_fix_log_rows':32,'non_target_ledger_hash_before':before_hash,'non_target_ledger_hash_after':after_hash,'ledger_unchanged_outside_target':True,'rollback':not apply,'assertions_pass':True}
        if apply: c.commit()
        else: c.rollback()
        print(json.dumps(result,ensure_ascii=False)); return result
    except Exception:
        if began: c.rollback()
        raise
    finally:
        if locked:
            try: release_global_write_lock(c)
            except Exception: pass
        if connection is None: c.close()
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref'); a=ap.parse_args(); run(a.apply,a.approval_ref)
