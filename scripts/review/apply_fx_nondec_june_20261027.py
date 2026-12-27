#!/usr/bin/env python3
import argparse,csv,json,uuid
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

APP='user_approved_20261027_fx_raw_tranche1'; MARK='+fx_raw_t1_nondec_20261027'

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); a=ap.parse_args()
    rows=list(csv.DictReader((ROOT/'research_outputs/fx_nondec_june_tranche_20261027.csv').open()))
    if len(rows)!=132: raise SystemExit(f'COUNT_MISMATCH {len(rows)}')
    c=connect_primary_db(readonly=not a.apply,timeout=600); ids={int(x['id']) for x in rows}; ready=[]; drift=[]; types={}
    for x in rows:
        table=x['table']; field=x['field']; rid=int(x['id']); cur=c.execute(f'SELECT {field} FROM {table} WHERE id=%s',(rid,)).fetchone()
        if not cur: drift.append((rid,'MISSING')); continue
        if abs(float(cur[0])-float(x['current_value']))>max(abs(float(x['current_value']))*.01,2e6): drift.append((rid,'DRIFT')); continue
        ct='canonical_cashflow_data' if table=='cash_flow_data' else 'canonical_financial_data'
        d=c.execute(f'SELECT id,source_row_id FROM {ct} WHERE source_row_id=%s',(rid,)).fetchall()
        if len(d)==1: targets=[(d[0][0],'direct')]
        else:
            k=c.execute(f'SELECT id,source_row_id FROM {ct} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND is_annual=%s',(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x['report_type'] or 'CFS',1 if int(x['quarter'] or 0)==0 else 0)).fetchall()
            if len(k)>1: targets=[(r[0],'HOLD_MULTI') for r in k]
            elif not k: targets=[(None,'no_canonical')]
            else: targets=[(k[0][0],'shared' if k[0][1] in ids else 'by_key')]
        for _,t in targets: types[t]=types.get(t,0)+1
        ready.append((x,ct,targets))
    print(json.dumps({'mode':'dry-run' if not a.apply else 'apply','cells':len(rows),'ready':len(ready),'drift':len(drift),'types':types,'drift_rows':drift[:10]},ensure_ascii=False))
    if not a.apply: return
    if drift or types.get('HOLD_MULTI',0): raise SystemExit(f'BLOCKED drift={len(drift)} hold={types.get("HOLD_MULTI",0)}')
    run='fx_raw_t1_nondec_20261027_'+uuid.uuid4().hex[:10]; backup=changed=logs=0
    try:
        for t in ('cash_flow_data','canonical_cashflow_data','financial_data','canonical_financial_data'):
            c.execute(f'CREATE TABLE IF NOT EXISTS {t}_backup_fx_raw_t1_nondec_20261027 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {t} WHERE false')
        for x,ct,targets in ready:
            if not x['new_correction_value']:
                raise SystemExit(f'MISSING_LIST_VALUE {x["stock_code"]}/{x["year"]}Q{x["quarter"]}/{x["field"]}')
            val=float(x['new_correction_value'])
            fin_truth.guard_fx_write(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x['report_type'] or 'CFS',x['field'],val,kind_override=x['column_kind'])
            alltargets=[(x['table'],int(x['id']))]+[(ct,i) for i,k in targets if k!='no_canonical']
            for t,i in alltargets:
                c.execute(f'INSERT INTO {t}_backup_fx_raw_t1_nondec_20261027 SELECT t.*, %s FROM {t} t WHERE t.id=%s',(run,i)); backup+=1
                c.execute(f"UPDATE {t} SET {x['field']}=%s,data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",(val,f'%{MARK}%',f' {MARK}',i)); changed+=1
                got=c.execute(f'SELECT {x["field"]} FROM {t} WHERE id=%s',(i,)).fetchone()[0]
                if abs(float(got)-val)>max(abs(val)*.01,2e6): raise RuntimeError(f'READBACK {t}/{i}')
            c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)",(x['table'],f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['field']}",'FX raw nondec June','current','new correction value',APP,run)); logs+=1
        c.commit(); print(json.dumps({'run_id':run,'changed':changed,'backup_rows':backup,'data_fix_log_rows':logs,'rerun':0,'types':types},ensure_ascii=False))
    except Exception: c.rollback(); raise
if __name__=='__main__': main()
