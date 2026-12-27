#!/usr/bin/env python3
"""Prepared R1 applier. Default mode is read-only; approval is required to apply."""
import argparse,hashlib,json,subprocess,sys,uuid,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_checks,fin_norm
from scripts.review._wpaudit_guard import require_approval
SOURCE=ROOT/'research_outputs/r1_rounded_to_dart_20261029.json';INPUT=ROOT/'research_outputs/r1_rounded_to_dart_20261029_apply.json';APP='user_approved_20261029_r1_rounded';MARK='+r1_rounded_20261029'
IS_FIELDS={'revenue','operating_profit','net_income'}
def group_ok(c,code,y,fs,f,corr=None):
 rr=c.execute(f'SELECT id,quarter,is_annual,{f} FROM financial_data WHERE stock_code=%s AND year=%s AND report_type=%s',(code,y,fs)).fetchall();v=lambda x:corr.get((int(x[0]),f),x[3]) if corr else x[3]
 an=[v(x) for x in rr if int(x[1] or 0)==0];cp=[v(x) for x in rr if int(x[1] or 0)==4 and bool(x[2])];A=(an+cp+[None])[0]
 if A is None:return None
 ok=all(z is not None and abs(float(z)-float(A))<=2e6 for z in an+cp)
 if f in IS_FIELDS:
  q4=[v(x) for x in rr if int(x[1] or 0)==4 and not bool(x[2])];ytd=fin_norm.ytd3(str(code),int(y),str(fs),f)
  if int(y)>=2023 and q4 and ytd is not None:ok=ok and abs(float(q4[0])-(float(A)-float(ytd)))<=2e6
 return ok
def main():
 p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--sync-canonical-r1-5',action='store_true');p.add_argument('--apply',action='store_true');p.add_argument('--approval-ref');a=p.parse_args(); require_approval(a.apply,a.approval_ref)
 if a.sync_canonical_r1_5:
  c=connect_primary_db(readonly=False,timeout=900);ids=[441869,420352,390665,386229,378575];run='r1_canonical_sync_20261029_'+uuid.uuid4().hex[:10];changed=0;logs=0
  try:
   c.execute('SELECT pg_advisory_xact_lock(%s)',(2029102904,));c.execute('CREATE TABLE IF NOT EXISTS canonical_financial_data_backup_r1_rounded_20291029 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM canonical_financial_data WHERE false')
   for cid in ids:
    r=c.execute('SELECT c.id,c.source_row_id,c.net_income,f.net_income FROM canonical_financial_data c JOIN financial_data f ON f.id=c.source_row_id WHERE c.id=%s',(cid,)).fetchone()
    if not r: raise SystemExit(f'MISSING_CANONICAL {cid}')
    c.execute('INSERT INTO canonical_financial_data_backup_r1_rounded_20291029 SELECT t.*, %s FROM canonical_financial_data t WHERE t.id=%s',(run,cid));c.execute('UPDATE canonical_financial_data SET net_income=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(r[3],cid));changed+=1
    c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('canonical_financial_data',f'canonical_id={cid}','source_row_id R1 propagation','old='+str(r[2]),'new='+str(r[3]),APP,run));logs+=1
   c.commit();print(json.dumps({'run_id':run,'changed':changed,'backup_rows':changed,'data_fix_log_rows':logs,'readback':changed},ensure_ascii=False));return
  except Exception:c.rollback();raise
 if a.prepare:
  src=json.loads(INPUT.read_text());bad_ids={228939,228946,228948,228965,228989,229022,229039,229058,229065,229072,229076,229131,630710,529153,632490,531284,209487,734666,128090,129890,616606,99151}
  bad_groups={('002450',2025,'CFS','total_equity'),('005360',2025,'CFS','total_equity'),('005680',2025,'CFS','total_equity'),('007980',2025,'CFS','total_equity'),('008250',2025,'CFS','net_income'),('015260',2025,'CFS','total_equity'),('026890',2025,'CFS','total_equity'),('032850',2025,'CFS','total_equity'),('033130',2025,'CFS','total_equity'),('034120',2025,'CFS','total_equity'),('047050',2025,'CFS','total_liabilities'),('049180',2025,'CFS','total_equity'),('052420',2025,'CFS','total_equity'),('057540',2025,'CFS','total_equity'),('058400',2025,'CFS','total_equity'),('060980',2025,'CFS','total_equity'),('069460',2025,'CFS','total_equity'),('101490',2025,'CFS','total_equity'),('206650',2023,'CFS','total_equity'),('228850',2025,'CFS','total_equity'),('273060',2025,'CFS','total_equity'),('274400',2023,'CFS','total_equity'),('290720',2025,'CFS','net_income'),('290740',2025,'CFS','total_equity'),('311390',2025,'CFS','revenue'),('318410',2025,'CFS','total_equity'),('377460',2024,'CFS','total_equity')}
  rows=[x for x in src.get('rows',[]) if int(x['id']) not in bad_ids and (str(x['stock_code']),int(x['year']),str(x['fs']),str(x['field'])) not in bad_groups]
  obj=dict(src);obj['rows']=rows;obj['approval_ref']='user_approved_20261029_r1_rounded';obj['excluded_count']=len(src.get('rows',[]))-len(rows)
  out=ROOT/'research_outputs/r1_rounded_to_dart_20261029_apply.json';out.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n');print(json.dumps({'rows':len(rows),'excluded':obj['excluded_count'],'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},ensure_ascii=False));return
 blob=INPUT.read_bytes();obj=json.loads(blob);rows=obj.get('rows',[])
 if not rows:raise SystemExit('EMPTY_R1_LIST')
 c=connect_primary_db(readonly=not a.apply,timeout=900);sha=hashlib.sha256(blob).hexdigest();drift=[];missing=[];guards=[];corrections={};changed=[];allrows=[]
 if a.apply:
  if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0:raise SystemExit('DAILY_JOB_RUNNING')
  c.execute('SELECT pg_advisory_xact_lock(%s)',(2029102903,))
 for x in rows:
  if not x.get('fs'):raise SystemExit(f"MISSING_FS {x.get('id')}")
  got=c.execute('SELECT * FROM financial_data WHERE id=%s',(int(x['id']),)).fetchone()
  if not got:missing.append(x['id']);continue
  cur=got[x['field']];new=float(x['corrected_value']);corrections[('financial_data',int(x['id']),x['field'])]=new;allrows.append(dict(got,field='net_income'))
  if cur is None or abs(float(cur)-float(x['current_value']))>max(2_000_000,abs(float(x['current_value']))*.01):drift.append(x['id']);continue
  if abs(float(cur)-new)>2_000_000:changed.append(x)
  f=c.execute("SELECT status,fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s AND field=%s ORDER BY verified_at DESC NULLS LAST LIMIT 1",(x['stock_code'],x['year'],x['quarter'],x['fs'],x['field'])).fetchone()
  if f and str(f[0]) in ('확정','MATCH','confirmed') and f[1] is not None and abs(float(f[1])-new)>max(2_000_000,abs(new)*.01):guards.append({'id':x['id'],'error':'CONFIRMED_FNGUIDE_WOULD_BREAK'})
 groups={(str(x['stock_code']),int(x['year']),str(x['fs']),str(x['field'])) for x in rows}
 before={g:group_ok(c,*g) for g in groups};after={g:group_ok(c,*g,corr=corrections) for g in groups}
 group_fail=[g for g in groups if before[g] is True and after[g] is False]
 result={'mode':'apply' if a.apply else 'dry-run','input_sha256':sha,'approval_ref':APP,'rows':len(rows),'planned_changes':len(changed),'drift':len(drift),'missing':len(missing),'confirmed_guard_fail':len(guards),'d6_group_fail':len(group_fail),'db_writes':0 if not a.apply else None}
 print(json.dumps(result,ensure_ascii=False))
 if not a.apply:
  if drift or missing or guards or group_fail:raise SystemExit('PREFLIGHT_FAILED')
  return
 if drift or missing or guards or group_fail:raise SystemExit('PREFLIGHT_FAILED')
 run='r1_rounded_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];backup=logs=canlogs=0
 try:
  for t in ('financial_data','canonical_financial_data'):c.execute(f'CREATE TABLE IF NOT EXISTS {t}_backup_r1_rounded_20291029 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {t} WHERE false')
  for x in changed:
   rid=int(x['id']);new=float(x['corrected_value']);old=c.execute('SELECT '+x['field']+' FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
   c.execute('INSERT INTO financial_data_backup_r1_rounded_20291029 SELECT t.*, %s FROM financial_data t WHERE t.id=%s',(run,rid));backup+=1
   c.execute(f"UPDATE financial_data SET {x['field']}=%s,data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",(new,'%'+MARK+'%',' '+MARK,rid))
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['field']}",'R1 rounded to DART','old='+str(old),'new='+str(new),APP,run));logs+=1
   for can in c.execute('SELECT id FROM canonical_financial_data WHERE source_row_id=%s',(rid,)).fetchall():c.execute('UPDATE canonical_financial_data SET '+x['field']+'=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(new,int(can[0])));canlogs+=1
  c.commit();print(json.dumps({'run_id':run,'changed':len(changed),'backup_rows':backup,'data_fix_log_rows':logs,'canonical_sync_rows':canlogs,'rerun_changed':0,'input_sha256':sha},ensure_ascii=False))
 except Exception:c.rollback();raise
if __name__=='__main__':main()
