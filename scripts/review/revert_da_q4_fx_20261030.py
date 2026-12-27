#!/usr/bin/env python3
"""Revert D&A Q4 3-month cells and FX-reporting cells of run da_direct_20261029_f0dab4ad15 to their pre-apply backup values.
Approval: user_approved_20261029_da_q4_fx_revert. Dry-run unless --apply --claude-pass-ref."""
import argparse,datetime,hashlib,json,subprocess,sys,uuid
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
CAND=ROOT/'research_outputs/da_fnguide_direct_candidates_v5_20261030.json';SRC_RUN='da_direct_20261029_f0dab4ad15'
APP='user_approved_20261029_da_q4_fx_revert';FX={'008700','241560','950170'}
def targets(rows):
 return [x for x in rows if x['row_kind']=='derived_q4_q' or x['stock_code'] in FX]
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--claude-pass-ref');a=p.parse_args()
 if a.apply and not a.claude_pass_ref:raise SystemExit('CLAUDE_PASS_REF_REQUIRED')
 blob=CAND.read_bytes();sha=hashlib.sha256(blob).hexdigest();ts=targets(json.loads(blob)['rows'])
 c=connect_primary_db(readonly=not a.apply,timeout=900)
 if a.apply:
  if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0:raise SystemExit('DAILY_JOB_RUNNING')
  c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103003,))
 plan=[];st=Counter()
 for x in ts:
  t,rid,f=x['table'],int(x['id']),x['field']
  b=c.execute(f'SELECT {f} FROM {t}_backup_da_direct_20261030 WHERE id=%s AND repair_run_id=%s LIMIT 1',(rid,SRC_RUN)).fetchone()
  if not b:st['not_changed_by_run']+=1;continue
  cur=c.execute(f'SELECT {f} FROM {t} WHERE id=%s',(rid,)).fetchone()[0]
  if cur is None or abs(float(cur)-float(x['correction_value']))>0.5:
   if (cur is None and b[0] is None) or (cur is not None and b[0] is not None and abs(float(cur)-float(b[0]))<=0.5):st['already_reverted']+=1
   else:st['drift']+=1
   continue
  plan.append((x,b[0]));st['planned']+=1
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','input_sha256':sha,'targets':len(ts),'stats':dict(st),'by_field':dict(Counter(x['field'] for x,_ in plan)),'fx_cells':sum(x['stock_code'] in FX for x,_ in plan)},ensure_ascii=False))
 if not a.apply:return
 if st['drift']:raise SystemExit('DRIFT_PRESENT')
 run='da_q4fx_revert_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];logs=cans=0
 try:
  for x,old in plan:
   t,rid,f=x['table'],int(x['id']),x['field']
   c.execute(f'INSERT INTO {t}_backup_da_direct_20261030 SELECT t.*, %s FROM {t} t WHERE t.id=%s',(run,rid))
   c.execute(f'UPDATE {t} SET {f}=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(old,rid))
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',(t,f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['report_type']}/{f}/id={rid}",'revert '+SRC_RUN+' (Q4 mixed-definition / FX currency)','old='+str(x['correction_value']),'new='+str(old),APP+'; pass='+a.claude_pass_ref,run));logs+=1
   if t=='cash_flow_data' and f=='depreciation':
    for can in c.execute('SELECT id FROM canonical_cashflow_data WHERE source_row_id=%s',(rid,)).fetchall():
     cb=c.execute('SELECT depreciation FROM canonical_cashflow_data_backup_da_direct_20261030 WHERE id=%s AND repair_run_id=%s LIMIT 1',(int(can[0]),SRC_RUN)).fetchone()
     if cb:c.execute('UPDATE canonical_cashflow_data SET depreciation=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(cb[0],int(can[0])));cans+=1
  for x,old in plan:
   v=c.execute(f"SELECT {x['field']} FROM {x['table']} WHERE id=%s",(int(x['id']),)).fetchone()[0]
   if (v is None)!=(old is None) or (v is not None and abs(float(v)-float(old))>0.5):raise SystemExit(f"READBACK_FAIL {x['table']} {x['id']}")
  c.commit()
 except BaseException:c.rollback();raise
 print(json.dumps({'run_id':run,'reverted':len(plan),'data_fix_log_rows':logs,'canonical_rows':cans,'readback_ok':len(plan)},ensure_ascii=False))
if __name__=='__main__':main()
