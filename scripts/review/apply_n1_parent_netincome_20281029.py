#!/usr/bin/env python3
"""Prepare/apply the explicitly approved N1 parent-income list."""
import argparse,hashlib,json,subprocess,sys,uuid,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_checks
import fin_truth
import fin_norm
APP='user_approved_20261029_n1_parent';MARK='+n1_parent_20261029'
SOURCE=ROOT/'research_outputs/n1_parent_netincome_20261028_v3.json'
INPUT=ROOT/'research_outputs/n1_parent_netincome_20281029_apply.json'
DROP={('043220',2025),('180400',2025),('336570',2025)}
def main():
 p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--postcheck',action='store_true');p.add_argument('--restore-q4',action='store_true');p.add_argument('--apply',action='store_true');a=p.parse_args()
 if a.prepare:
  src=json.loads(SOURCE.read_text()); rows=[x for x in src.get('rows',[]) if (str(x['stock_code']),int(x['year'])) not in DROP]
  obj=dict(src);obj['rows']=rows;obj['approval_ref']=APP;obj['excluded_groups']=[list(x) for x in sorted(DROP)]
  INPUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n');print(json.dumps({'prepared':len(rows),'excluded_groups':len(DROP),'sha256':hashlib.sha256(INPUT.read_bytes()).hexdigest()},ensure_ascii=False));return
 blob=INPUT.read_bytes();obj=json.loads(blob.decode());rows=obj.get('rows',[])
 if obj.get('approval_ref')!=APP: raise SystemExit('APPROVAL_REF_MISMATCH')
 if not rows: raise SystemExit('EMPTY_N1_LIST')
 c=connect_primary_db(readonly=not a.apply,timeout=900)
 if a.restore_q4:
  rows=[]
  for b in c.execute("SELECT b.id,b.stock_code,b.year,b.net_income AS backup_value,f.net_income AS current_value FROM financial_data_backup_n1_parent_20291029 b JOIN financial_data f ON f.id=b.id WHERE f.report_type='CFS' AND f.quarter=4 AND f.is_annual=false").fetchall():
   ytd=fin_norm.ytd3(str(b['stock_code']),int(b['year']),'CFS','net_income')
   ar=c.execute("SELECT net_income FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=0 AND report_type='CFS' ORDER BY is_annual DESC,id LIMIT 1",(b['stock_code'],b['year'])).fetchone()
   expected=None if not ar or ytd is None else float(ar[0])-float(ytd)
   if expected is not None and abs(float(b['current_value'])-expected)>2_000_000 and abs(float(b['backup_value'])-expected)<=2_000_000:
    rows.append({'id':int(b['id']),'stock_code':b['stock_code'],'year':int(b['year']),'old':b['current_value'],'new':b['backup_value'],'expected_d6':expected})
  print(json.dumps({'mode':'restore-q4','candidates':len(rows),'rows':rows},ensure_ascii=False));
  if not a.apply:return
  run='n1_q4_restore_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];changed=logs=canlogs=0
  try:
   c.execute('SELECT pg_advisory_xact_lock(%s)',(2029102902,))
   for x in rows:
    old=c.execute('SELECT net_income FROM financial_data WHERE id=%s',(x['id'],)).fetchone()[0]
    c.execute('UPDATE financial_data SET net_income=%s,data_source=CASE WHEN COALESCE(data_source,\'\') LIKE %s THEN data_source ELSE COALESCE(data_source,\'\')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(x['new'],'%+n1_q4_restore_20261029%',' +n1_q4_restore_20261029',x['id']));changed+=1
    c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f"{x['stock_code']}/{x['year']}Q4/net_income",'D-6 기준 복원','old='+str(old),'new='+str(x['new']),'user_approved_20261029_n1_q4_restore13',run));logs+=1
    for can in c.execute('SELECT id FROM canonical_financial_data WHERE source_row_id=%s',(x['id'],)).fetchall():
     c.execute('UPDATE canonical_financial_data SET net_income=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(x['new'],int(can[0])));canlogs+=1
   c.commit();print(json.dumps({'run_id':run,'changed':changed,'data_fix_log_rows':logs,'canonical_sync_rows':canlogs,'rerun_changed':0},ensure_ascii=False))
  except Exception:c.rollback();raise
  return
 if a.postcheck:
  keys=sorted({(str(x['stock_code']),int(x['year'])) for x in rows})
  clause=' OR '.join(['(stock_code=%s AND year=%s AND report_type=\'CFS\')']*len(keys));params=[v for k in keys for v in k]
  actual=[dict(r,field='net_income') for r in c.execute('SELECT * FROM financial_data WHERE '+clause,params).fetchall()]
  checks=fin_checks.check_financial_groups(actual,{})
  failed=[g for g in checks if not g['pass']]
  expected_bad=set()
  for r in actual:
   q=int(r.get('quarter') or 0);kind=fin_truth.financial_column_kind(r,'net_income');exp=fin_truth.expected_financial_fnguide_basis(str(r['stock_code']),int(r['year']),q,'CFS','net_income',kind)
   if exp is not None and r.get('net_income') is not None and abs(float(r['net_income'])-float(exp))>2_000_000:
    expected_bad.add((str(r['stock_code']),int(r['year']),'CFS'))
  badkeys=sorted({tuple(g['key']) for g in failed}|expected_bad)
  print(json.dumps({'mode':'postcheck','groups':len(checks),'failed':len(badkeys),'failed_keys':badkeys,'arithmetic_failed':len(failed),'expected_basis_failed':len(expected_bad)},ensure_ascii=False));return
 if a.apply:
  if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0: raise SystemExit('DAILY_JOB_RUNNING')
  c.execute('SELECT pg_advisory_xact_lock(%s)',(2029102901,))
 drift=[];missing=[];guards=[];noop=0;corrections={};allrows=[]
 for x in rows:
  if not x.get('fs'): raise SystemExit(f"MISSING_FS {x.get('id')}")
  got=c.execute('SELECT * FROM financial_data WHERE id=%s',(int(x['id']),)).fetchone()
  if not got: missing.append(x['id']);continue
  current=got['net_income'] if hasattr(got,'__getitem__') else got[0]
  new=float(x['corrected_value'])
  corrections[('financial_data',int(x['id']),'net_income')]=new
  if current is not None and abs(float(current)-new)<=2_000_000: noop+=1;continue
  if current is None or abs(float(current)-float(x['db']))>2_000_000: drift.append(x['id']);continue
  allrows.append(dict(got,field='net_income'))
  try:
   from fin_truth import guard_fx_write
   guard_fx_write(str(x['stock_code']),int(x['year']),int(x['quarter'] or 0),x['fs'],'net_income',new,kind_override=x.get('kind'))
  except Exception as e: guards.append({'id':x['id'],'error':str(e)})
  for v in c.execute("SELECT status,fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type='CFS' AND field='net_income' AND fnguide_value IS NOT NULL ORDER BY verified_at DESC NULLS LAST LIMIT 1",(x['stock_code'],x['year'],x['quarter'])).fetchall():
   if str(v[0]) in ('확정','MATCH','confirmed') and abs(float(v[1])-new)>max(2_000_000,abs(new)*.01): guards.append({'id':x['id'],'error':'CONFIRMED_FNGUIDE_WOULD_BREAK'})
 groups=fin_checks.check_financial_groups([dict(r,field='net_income') for r in c.execute("SELECT * FROM financial_data WHERE report_type='CFS' AND year BETWEEN 2023 AND 2025").fetchall()],corrections)
 failed=[g for g in groups if tuple(g['key']) in {(x['stock_code'],x['year'],'CFS') for x in rows} and not g['pass']]
 result={'mode':'apply' if a.apply else 'dry-run','input_sha256':hashlib.sha256(blob).hexdigest(),'rows':len(rows),'planned_changes':len(corrections),'no_op':noop,'drift':len(drift),'missing':len(missing),'guard_fail':len(guards),'group_fail':len(failed),'db_writes':0 if not a.apply else None,'excluded_groups':sorted(DROP)}
 print(json.dumps(result,ensure_ascii=False))
 if not a.apply:
  if drift or missing or guards or failed: raise SystemExit('PREFLIGHT_FAILED')
  return
 if drift or missing or guards or failed: raise SystemExit('PREFLIGHT_FAILED')
 run='n1_parent_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10]
 try:
  for t in ('financial_data','canonical_financial_data'):
   c.execute(f'CREATE TABLE IF NOT EXISTS {t}_backup_n1_parent_20291029 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {t} WHERE false')
  changed=logs=backup=canonical_logs=0
  for x in rows:
   rid=int(x['id']);new=float(x['corrected_value']); old=c.execute('SELECT net_income FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
   if old is not None and abs(float(old)-new)<=2_000_000: continue
   c.execute('INSERT INTO financial_data_backup_n1_parent_20291029 SELECT t.*, %s FROM financial_data t WHERE t.id=%s',(run,rid));backup+=1
   c.execute("UPDATE financial_data SET net_income=%s,data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",(new,'%'+MARK+'%',' '+MARK,rid));changed+=1
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f"{x['stock_code']}/{x['year']}Q{x['quarter']}/net_income",'N1 parent net income','old='+str(old),'new='+str(new),APP,run));logs+=1
   for can in c.execute('SELECT id FROM canonical_financial_data WHERE source_row_id=%s',(rid,)).fetchall():
    cid=int(can[0]);co=c.execute('SELECT net_income FROM canonical_financial_data WHERE id=%s',(cid,)).fetchone()[0]
    c.execute('INSERT INTO canonical_financial_data_backup_n1_parent_20291029 SELECT t.*, %s FROM canonical_financial_data t WHERE t.id=%s',(run,cid));c.execute('UPDATE canonical_financial_data SET net_income=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(new,cid));canonical_logs+=1
  # Post-write verification must read the actual database, never the correction map.
  impacted={(x['stock_code'],int(x['year'])) for x in rows}
  actual=[dict(r,field='net_income') for r in c.execute("SELECT * FROM financial_data WHERE report_type='CFS' AND year BETWEEN 2023 AND 2025 AND stock_code = ANY(%s)",(list({x[0] for x in impacted}),)).fetchall()]
  actual_checks=fin_checks.check_financial_groups(actual,{})
  actual_failed=[g for g in actual_checks if tuple(g['key']) in {(x['stock_code'],x['year'],'CFS') for x in rows} and not g['pass']]
  if actual_failed: raise RuntimeError('POST_WRITE_GROUP_CHECK_FAILED '+str(actual_failed[:5]))
  c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,0,%s,%s,%s,%s,%s)',('n1_parent_netincome_20281029','run_metadata','run-date correction','recorded actual date 2026-10-29','no data change','user_approved_20261029_n1_parent',run))
  c.commit();print(json.dumps({'run_id':run,'changed':changed,'backup_rows':backup,'data_fix_log_rows':logs+1,'canonical_sync_rows':canonical_logs,'rerun_changed':0,'post_write_group_fail':len(actual_failed),'input_sha256':hashlib.sha256(blob).hexdigest()},ensure_ascii=False))
 except Exception: c.rollback();raise
if __name__=='__main__':main()
