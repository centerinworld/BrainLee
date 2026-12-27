#!/usr/bin/env python3
"""Apply only the approved FX cash-flow dry-run list.

Default is read-only.  ``--apply`` is intentionally explicit, requires the
fixed approval reference, uses one transaction plus backups/readback, and
refuses drift or raw-currency values.  The current task does not invoke it.
"""
from __future__ import annotations
import argparse, json, subprocess, sys, uuid
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
APPROVAL='user_approved_20261026_fx_cashflow_recalc'
FIELDS=('operating_cf','investing_cf','financing_cf','operating_cf_q','investing_cf_q','financing_cf_q')

def load_candidates():
    p=ROOT/'research_outputs/fx_cashflow_recalc_dryrun_20261026.json'
    d=json.loads(p.read_text())
    return [x for x in d.get('rows',[]) if x.get('verdict') in ('DB_ERROR','RAW_CURRENCY')]

def candidate_state(current, old, new):
    if current is None: return 'MISSING'
    if new is not None and abs(float(current)-float(new)) <= max(abs(float(new))*0.01,2_000_000): return 'ALREADY_APPLIED'
    if old is None or abs(float(current)-float(old)) > max(abs(float(old))*0.01,2_000_000): return 'DRIFT'
    return 'READY'

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref'); a=ap.parse_args()
    if a.apply and a.approval_ref != APPROVAL: raise SystemExit(f'approval_ref required: {APPROVAL}')
    conn=connect_primary_db(readonly=not a.apply,timeout=120); candidates=load_candidates(); plan=[]; drift=[]; already=0
    for x in candidates:
        table=x['table']; field=x['field']; row=conn.execute(f'SELECT id,stock_code,year,quarter,report_type,{field} FROM {table} WHERE id=%s',(x['id'],)).fetchone()
        if not row: drift.append({**x,'reason':'MISSING_ROW'}); continue
        state=candidate_state(row[5],x.get('db_value'),x.get('expected_krw'))
        if state=='DRIFT': drift.append({**x,'actual':row[5],'reason':'DRIFT'}); continue
        if state=='ALREADY_APPLIED': already+=1; continue
        fin_truth.guard_fx_write(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x.get('report_type') or 'CFS',field,x['expected_krw'],kind_override=x.get('column_kind'))
        plan.append({**x,'actual':row[5]})
    if not a.apply:
        out={'mode':'dry-run','approval_ref':APPROVAL,'candidate_count':len(plan),'drift_count':len(drift),'already_applied':already,'plan':plan,'drift':drift,'db_writes':0,'git_dirty':bool(subprocess.check_output(['git','-C',str(ROOT),'status','--porcelain'],text=True).strip())}
        (ROOT/'research_outputs/fx_cashflow_apply_plan_20261027.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n'); print(json.dumps(out,ensure_ascii=False,indent=2,default=str)); return
    if drift: raise SystemExit(f'DRIFT: {len(drift)} rows')
    run_id=f'fx_cashflow_recalc_20261027_{uuid.uuid4().hex[:10]}'; changed=0; backups=0
    try:
        for table in ('cash_flow_data','canonical_cashflow_data'):
            backup=f'{table}_backup_fx_recalc_20261027'
            conn.execute(f'CREATE TABLE IF NOT EXISTS {backup} AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {table} WHERE false')
        for x in plan:
            table=x['table']; field=x['field']; bid=conn.execute(f'SELECT id FROM {table} WHERE id=%s',(x['id'],)).fetchone()[0]
            conn.execute(f'INSERT INTO {table}_backup_fx_recalc_20261027 SELECT t.*, %s FROM {table} t WHERE t.id=%s AND NOT EXISTS (SELECT 1 FROM {table}_backup_fx_recalc_20261027 b WHERE b.id=t.id)',(run_id,bid)); backups+=1
            conn.execute(f'UPDATE {table} SET {field}=%s, data_source=%s, updated_at=CURRENT_TIMESTAMP WHERE id=%s',(x['expected_krw'],f'fx_recalc:{run_id}',bid)); changed+=1
            if table=='cash_flow_data':
                conn.execute(f'UPDATE canonical_cashflow_data SET {field}=%s, data_source=%s, updated_at=CURRENT_TIMESTAMP WHERE source_row_id=%s',(x['expected_krw'],f'fx_recalc:{run_id}',bid))
        if changed: conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,%s,%s,%s,%s,%s,%s,%s,%s)",('cash_flow_data+canonical_cashflow_data','FX cashflow recalculation',changed,'fin_truth expected_krw','old FX/raw candidates','KRW expected values',APPROVAL,run_id))
        for x in plan:
            got=conn.execute(f'SELECT {x["field"]} FROM {x["table"]} WHERE id=%s',(x['id'],)).fetchone()[0]
            if got is None or abs(float(got)-float(x['expected_krw']))>max(abs(float(x['expected_krw']))*.01,2_000_000): raise RuntimeError(f'readback failed {x["id"]}')
        conn.commit(); print(json.dumps({'mode':'apply','run_id':run_id,'changed':changed,'backups':backups,'approval_ref':APPROVAL},ensure_ascii=False))
    except Exception:
        conn.rollback(); raise
if __name__=='__main__': main()
