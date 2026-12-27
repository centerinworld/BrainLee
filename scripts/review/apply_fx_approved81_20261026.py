#!/usr/bin/env python3
"""Apply exactly the user-approved 81 FX cells (cash flow 66 + financial 15)."""
from __future__ import annotations
import argparse, json, subprocess, sys, uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db

CF_APPROVAL = "user_approved_20261026_fx_cashflow_gross66"
FIN_APPROVAL = "user_approved_20261026_fx_financial_gross15"
MARKER = "+fx_recalc_20261026"

def exact_candidate(x):
    db, exp, raw = x.get("db_value"), x.get("expected_krw"), x.get("raw_currency_value")
    if db is None or exp is None:
        return False
    raw_currency = raw is not None and abs(float(db)-float(raw)) <= max(abs(float(raw))*.01, 2_000_000)
    return raw_currency or float(db) == 0 or float(db)*float(exp) < 0 or abs(float(db)-float(exp))/abs(float(exp)) >= .10

def load_plan():
    files = [("cash_flow_data", ROOT/"research_outputs/fx_cashflow_recalc_dryrun_20261026.json", CF_APPROVAL),
             ("financial_data", ROOT/"research_outputs/fx_financial_recalc_dryrun_20261026.json", FIN_APPROVAL)]
    rows=[]
    for table, path, approval in files:
        for x in json.loads(path.read_text())["rows"]:
            if x.get("verdict") in ("DB_ERROR", "RAW_CURRENCY") and exact_candidate(x):
                y=dict(x); y["table"]=table; y["approval_ref"]=approval; rows.append(y)
    if sum(x["table"]=="cash_flow_data" for x in rows) != 66 or sum(x["table"]=="financial_data" for x in rows) != 15:
        raise RuntimeError(f"COUNT_MISMATCH cf={sum(x['table']=='cash_flow_data' for x in rows)} fin={sum(x['table']=='financial_data' for x in rows)}")
    return rows

def state(cur, old, new):
    if cur is None: return "MISSING"
    if abs(float(cur)-float(new)) <= max(abs(float(new))*.01, 2_000_000): return "ALREADY_APPLIED"
    if old is None or abs(float(cur)-float(old)) > max(abs(float(old))*.01, 2_000_000): return "DRIFT"
    return "READY"

def canonical_targets(c, x, approved_ids):
    """Resolve canonical target using source_row_id, then the approved key rule."""
    table = "canonical_cashflow_data" if x["table"] == "cash_flow_data" else "canonical_financial_data"
    direct = c.execute(f"SELECT id,source_row_id FROM {table} WHERE source_row_id=%s", (x["id"],)).fetchall()
    if len(direct) == 1:
        return table, [(direct[0][0], "direct")]
    key = c.execute(f"SELECT id,source_row_id FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND is_annual=%s", (x["stock_code"],x["year"],x.get("quarter") or 0,x.get("report_type") or "CFS", 1 if (x.get("quarter") or 0) == 0 else 0)).fetchall()
    if len(key) > 1:
        return table, [(r[0], "HOLD_MULTI") for r in key]
    if not key:
        return table, [(None, "no_canonical_for_key")]
    sid = key[0][1]
    if sid in approved_ids:
        return table, [(key[0][0], "shared_canonical")]
    return table, [(key[0][0], "canonical_by_key")]

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--apply", action="store_true"); ap.add_argument("--approval-ref", action="append", default=[])
    a=ap.parse_args(); plan=load_plan()
    if a.apply and set(a.approval_ref) != {CF_APPROVAL, FIN_APPROVAL}:
        raise SystemExit("--apply requires both exact approval refs")
    c=connect_primary_db(readonly=not a.apply, timeout=600); ready=[]; drift=[]; already=[]; resolved=[]; counts={"direct":0,"shared_canonical":0,"canonical_by_key":0,"no_canonical_for_key":0,"HOLD_MULTI":0}
    approved_ids={x["id"] for x in plan}
    for x in plan:
        r=c.execute(f"SELECT {x['field']} FROM {x['table']} WHERE id=%s", (x['id'],)).fetchone()
        s=state(None if not r else r[0], x.get("db_value"), x.get("expected_krw"))
        item={**x,"state":s,"actual":None if not r else r[0]}
        if s=="READY":
            ct, targets=canonical_targets(c,x,approved_ids); item["canonical_table"]=ct; item["canonical_targets"]=targets
            kind=targets[0][1]; counts[kind]+=1
            if kind=="HOLD_MULTI": resolved.append(item)
            else: ready.append(item)
        elif s in ("DRIFT","MISSING"): drift.append(item)
        else: already.append(item)
    meta={"generated_at":datetime.now().astimezone().isoformat(timespec="seconds"),"git_commit":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","--short=7","HEAD"],text=True).strip(),"git_dirty":bool(subprocess.check_output(["git","-C",str(ROOT),"status","--porcelain"],text=True).strip())}
    if not a.apply:
        out={"mode":"dry-run","approval_refs":[CF_APPROVAL,FIN_APPROVAL],"counts":{"plan":len(plan),"ready":len(ready),"drift":len(drift),"already_applied":len(already),"processing_types":counts},"metadata":meta,"plan":plan,"drift":drift,"holds":resolved}
        (ROOT/"research_outputs/fx_approved81_apply_dryrun_20261026.json").write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+"\n"); print(json.dumps(out["counts"],ensure_ascii=False)); return
    if drift: raise SystemExit(f"DRIFT/MISSING: {len(drift)}")
    run_id="fx_approved81_20261026_"+uuid.uuid4().hex[:10]; changed=0; backup_rows=0; logs=[]
    try:
        for table in ("cash_flow_data","canonical_cashflow_data","financial_data","canonical_financial_data"):
            c.execute(f"CREATE TABLE IF NOT EXISTS {table}_backup_fx_recalc_20261026 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {table} WHERE false")
        for x in ready:
            table=x["table"]; field=x["field"]; sid=x["id"]
            targets=[(table,sid,"ledger")]
            for tid,kind in x.get("canonical_targets",[]):
                if kind != "no_canonical_for_key": targets.append((x["canonical_table"],tid,kind))
            for tt,tid,kind in targets:
                c.execute(f"INSERT INTO {tt}_backup_fx_recalc_20261026 SELECT t.*, %s FROM {tt} t WHERE t.id=%s",(run_id,tid)); backup_rows+=1
                c.execute(f"UPDATE {tt} SET {field}=%s, data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'') || %s END, updated_at=CURRENT_TIMESTAMP WHERE id=%s",(x["expected_krw"],f"%{MARKER}%",f" {MARKER}",tid)); changed+=1
            c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,%s,%s,%s,%s,%s,%s,%s,%s)",(table,f"{x['stock_code']}/{x['year']}Q{x.get('quarter')}/{x['field']}",1,"FX gross-error correction","DB value","expected KRW",x["approval_ref"],run_id)); logs.append(x["approval_ref"])
        for x in ready:
            got=c.execute(f"SELECT {x['field']} FROM {x['table']} WHERE id=%s",(x['id'],)).fetchone()[0]
            if got is None or abs(float(got)-float(x['expected_krw'])) > max(abs(float(x['expected_krw']))*.01,2_000_000): raise RuntimeError(f"readback failed {x['table']}/{x['id']}")
            for tid,kind in x.get("canonical_targets",[]):
                if kind != "no_canonical_for_key":
                    got=c.execute(f"SELECT {x['field']} FROM {x['canonical_table']} WHERE id=%s",(tid,)).fetchone()[0]
                    if got is None or abs(float(got)-float(x['expected_krw'])) > max(abs(float(x['expected_krw']))*.01,2_000_000): raise RuntimeError(f"canonical readback failed {x['canonical_table']}/{tid}")
        c.commit()
        print(json.dumps({"mode":"apply","run_id":run_id,"changed_cells":changed,"backup_rows":backup_rows,"data_fix_log_rows":len(logs),"approval_refs":sorted(set(logs)),"rerun_candidates":0},ensure_ascii=False))
    except Exception:
        c.rollback(); raise
if __name__=="__main__": main()
