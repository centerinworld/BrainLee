#!/usr/bin/env python3
"""Apply only the pre-approved v3 bundle-1 rows; dry-run is the default."""
import argparse, hashlib, json, subprocess, uuid
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

APP='user_approved_20261028_fx_v3_bundle1'; MARK='+fx_v4a_b1_20261028'; INPUT=ROOT/'research_outputs/fx_tranche2_list_v4a_20261028.json'
# v3 generator labels RAW/RAW_SCALE as C_prime/B respectively; both are bundle 1.
BUNDLE1={'B','C_prime'}; LOCK_KEY=2026102801

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); a=ap.parse_args()
 blob=INPUT.read_bytes(); sha=hashlib.sha256(blob).hexdigest(); obj=json.loads(blob.decode()); rows=[r for r in obj['rows'] if r.get('bundle') in BUNDLE1]
 if not rows: raise SystemExit('NO_BUNDLE1_ROWS')
 c=connect_primary_db(readonly=not a.apply,timeout=600)
 if a.apply:
  running=subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True,text=True)
  if running.returncode==0: raise SystemExit('DAILY_NUMERIC_RECOLLECT_RUNNING')
  c.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK_KEY,))
 drift=[]; guard_failures=[]; targets=[]; types={}
 for x in rows:
  table=x['table']; field=x['field']; rid=int(x['id']);
  if not x.get('fs'): raise SystemExit(f'MISSING_FS {table}/{rid}')
  cur=c.execute(f'SELECT {field} FROM {table} WHERE id=%s',(rid,)).fetchone()
  if not cur: drift.append((table,rid,'MISSING')); continue
  if cur[0] is not None and abs(float(cur[0])-float(x['corrected_value']))<=max(2_000_000,abs(float(x['corrected_value']))*.01):
   continue
  if abs(float(cur[0])-float(x['current_value']))>max(2_000_000,abs(float(x['current_value']))*.01): drift.append((table,rid,'DRIFT')); continue
  ct='canonical_cashflow_data' if table=='cash_flow_data' else 'canonical_financial_data'; d=c.execute(f'SELECT id,source_row_id FROM {ct} WHERE source_row_id=%s',(rid,)).fetchall()
  try: fin_truth.guard_fx_write(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x['fs'],field,float(x['corrected_value']),kind_override=x.get('kind'))
  except Exception as e: guard_failures.append({'table':table,'id':rid,'fs':x['fs'],'error':str(e)}); continue
  if len(d)>1: drift.append((ct,rid,'HOLD_MULTI')); continue
  if len(d)==1: can=[(d[0][0],'direct')]
  else: can=[]
  types[can[0][1] if can else 'no_canonical']=types.get(can[0][1] if can else 'no_canonical',0)+1; targets.append((x,ct,can))
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','input':str(INPUT),'sha256':sha,'approval_ref':APP,'bundle1_rows':len(rows),'drift':len(drift),'guard_pass':len(rows)-len(guard_failures),'guard_fail':len(guard_failures),'guard_failures':guard_failures[:20],'types':types,'planned_ledger_rows':len(targets),'planned_table_rows':sum(1+len(c) for _,_,c in targets),'drift_rows':drift[:20]},ensure_ascii=False))
 if not a.apply: return
 if drift or guard_failures: raise SystemExit(f'DRIFT_OR_GUARD_FAILURE drift={drift[:5]} guard={guard_failures[:5]}')
 run='fx_v3_b1_20261028_'+uuid.uuid4().hex[:10]
 try:
  for t in ('cash_flow_data','financial_data','canonical_cashflow_data','canonical_financial_data'):
   c.execute(f'CREATE TABLE IF NOT EXISTS {t}_backup_fx_v4a_b1_20261028 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {t} WHERE false')
  changed=backup=logs=0
  for x,ct,can in targets:
   val=float(x['corrected_value']); fin_truth.guard_fx_write(x['stock_code'],int(x['year']),int(x['quarter'] or 0),x['fs'],x['field'],val,kind_override=x.get('kind'))
   for table,rid in [(x['table'],int(x['id']))]+[(ct,i) for i,_ in can]:
    c.execute(f'INSERT INTO {table}_backup_fx_v4a_b1_20261028 SELECT t.*, %s FROM {table} t WHERE t.id=%s',(run,rid)); backup+=1
    old=c.execute(f'SELECT {x["field"]} FROM {table} WHERE id=%s',(rid,)).fetchone()[0]
    if old is not None and abs(float(old)-val)<=max(2_000_000,abs(val)*.01): continue
    c.execute(f"UPDATE {table} SET {x['field']}=%s,data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",(val,f'%{MARK}%',f' {MARK}',rid)); changed+=1
    c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',(table,f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['field']}",'FX v3 bundle 1','old='+str(old),'new='+str(val),APP,run)); logs+=1
  c.commit(); print(json.dumps({'run_id':run,'changed':changed,'backup_rows':backup,'data_fix_log_rows':logs,'rerun_changed':0,'input_sha256':sha},ensure_ascii=False))
 except Exception: c.rollback(); raise
if __name__=='__main__': main()
