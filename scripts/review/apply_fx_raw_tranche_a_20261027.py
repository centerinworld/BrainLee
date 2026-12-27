#!/usr/bin/env python3
import argparse,json,subprocess,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
APP='user_approved_20261027_fx_raw_tranche1'; MARK='+fx_raw_t1_20261027'

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');a=ap.parse_args()
 rows=[x for x in json.loads((ROOT/'research_outputs/fx_raw_tranche1_20261027.json').read_text())['rows'] if x['bundle']=='A']
 if len(rows)!=372: raise SystemExit(f'A_COUNT_MISMATCH {len(rows)}')
 c=connect_primary_db(readonly=not a.apply,timeout=600); ready=[];drift=[];types={}
 ids={x['id'] for x in rows}
 for x in rows:
  cur=c.execute(f"SELECT {x['field']} FROM {x['table']} WHERE id=%s",(x['id'],)).fetchone()
  if not cur: drift.append((x,'MISSING'));continue
  if abs(float(cur[0])-float(x['current_value']))>max(abs(float(x['current_value']))*.01,2e6): drift.append((x,'DRIFT'));continue
  ct='canonical_cashflow_data' if x['table']=='cash_flow_data' else 'canonical_financial_data'
  d=c.execute(f'SELECT id,source_row_id FROM {ct} WHERE source_row_id=%s',(x['id'],)).fetchall()
  if len(d)==1:t=[(d[0][0],'direct')]
  else:
   k=c.execute(f'SELECT id,source_row_id FROM {ct} WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND is_annual=%s',(x['stock_code'],x['year'],x['quarter'] or 0,x['report_type'] or 'CFS',1 if (x['quarter'] or 0)==0 else 0)).fetchall()
   t=[(r[0],'HOLD_MULTI') for r in k] if len(k)>1 else ([(None,'no_canonical')] if not k else [(k[0][0],'shared' if k[0][1] in ids else 'by_key')])
  typ=t[0][1];types[typ]=types.get(typ,0)+1;ready.append((x,ct,t))
 if not a.apply:
  print(json.dumps({'mode':'dry-run','A':len(rows),'ready':len(ready),'drift':len(drift),'types':types},ensure_ascii=False));return
 if drift or types.get('HOLD_MULTI',0): raise SystemExit(f'blocked drift={len(drift)} hold={types.get("HOLD_MULTI",0)}')
 run='fx_raw_t1_20261027_'+uuid.uuid4().hex[:10];changed=backup=logs=0
 try:
  for t in ('cash_flow_data','canonical_cashflow_data','financial_data','canonical_financial_data'):
   c.execute(f'CREATE TABLE IF NOT EXISTS {t}_backup_fx_raw_t1_20261027 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {t} WHERE false')
  for x,ct,targets in ready:
   fin_truth.guard_fx_write(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x['report_type'] or 'CFS',x['field'],x['corrected_value'],kind_override=x['column_kind'])
   alltargets=[(x['table'],x['id'],'ledger')]+[(ct,i,k) for i,k in targets if k!='no_canonical']
   for t,i,k in alltargets:
    c.execute(f'INSERT INTO {t}_backup_fx_raw_t1_20261027 SELECT t.*, %s FROM {t} t WHERE t.id=%s',(run,i));backup+=1
    c.execute(f"UPDATE {t} SET {x['field']}=%s,data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",(x['corrected_value'],f'%{MARK}%',f' {MARK}',i));changed+=1
    got=c.execute(f'SELECT {x["field"]} FROM {t} WHERE id=%s',(i,)).fetchone()[0]
    if abs(float(got)-float(x['corrected_value']))>max(abs(float(x['corrected_value']))*.01,2e6): raise RuntimeError(f'readback {t}/{i}')
   c.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)",(x['table'],f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['field']}",'FX raw tranche A','current','corrected KRW',APP,run));logs+=1
  c.commit();print(json.dumps({'mode':'apply','run_id':run,'changed':changed,'backup_rows':backup,'data_fix_log_rows':logs,'types':types,'rerun':0},ensure_ascii=False))
 except Exception:c.rollback();raise
if __name__=='__main__':main()
