#!/usr/bin/env python3
import argparse,datetime,hashlib,json,subprocess,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.scale_guard_20261030 import scale_suspect
INPUT=ROOT/'research_outputs/fx_q2_25_apply_20261031.json';APP='user_approved_20261031_ofs_fx_batch';PASS='claude_pass_20261031_ofs_fx_batch'
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--claude-pass-ref');a=p.parse_args();blob=INPUT.read_bytes();obj=json.loads(blob);rows=obj['rows'];sha=hashlib.sha256(blob).hexdigest();c=connect_primary_db(readonly=not a.apply,timeout=900);drift=[];changes=[]
 for x in rows:
  r=c.execute(f"SELECT {x['field']} FROM financial_data WHERE id=%s",(x['id'],)).fetchone()
  if not r:drift.append({'id':x['id'],'reason':'missing'});continue
  cur=r[0]
  if cur is None:drift.append({'id':x['id'],'reason':'DB_NULL'});continue
  if abs(float(cur)-float(x['corrected_value']))<=.5:continue
  if scale_suspect(cur,x['corrected_value']):drift.append({'id':x['id'],'reason':'SCALE_SUSPECT','current':cur,'new':x['corrected_value']});continue
  if abs(float(cur)-float(x['db_value']))>.5:drift.append({'id':x['id'],'reason':'DRIFT','current':cur,'listed':x['db_value']});continue
  changes.append(x)
 result={'mode':'apply' if a.apply else 'dry-run','input_sha256':sha,'approval_ref':APP,'rows':len(rows),'planned_cells':len(changes),'planned_rows':len({x['id'] for x in changes}),'drift':drift,'db_writes':0 if not a.apply else None}
 if not a.apply:print(json.dumps(result,ensure_ascii=False));return
 if a.claude_pass_ref!=PASS:raise SystemExit('CLAUDE_PASS_REQUIRED')
 if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0:raise SystemExit('DAILY_JOB_RUNNING')
 hard=[x for x in drift if x['reason']!='DB_NULL']
 result['held']=len(drift)-len(hard)
 if hard:print(json.dumps(result,ensure_ascii=False));raise SystemExit('PREFLIGHT_FAILED')
 c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103011,));run='fx_q2_ecos_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];logs=backup=readback=0
 try:
  c.execute('CREATE TABLE IF NOT EXISTS financial_data_backup_fx_q2_ecos_20261031 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM financial_data WHERE false')
  for x in changes:
   rid=int(x['id']);f=x['field'];new=float(x['corrected_value']);old=c.execute(f'SELECT {f} FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
   c.execute('INSERT INTO financial_data_backup_fx_q2_ecos_20261031 SELECT t.*, %s FROM financial_data t WHERE t.id=%s',(run,rid));backup+=1
   c.execute(f"UPDATE financial_data SET {f}=%s,data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",(new,'%+fx_ecos%',' +fx_ecos',rid))
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f'id={rid}/{f}','FX Q2 ECOS','old='+str(old),'new='+str(new),APP,run));logs+=1
   got=c.execute(f'SELECT {f} FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
   if abs(float(got)-new)>.5:raise SystemExit('READBACK_FAIL '+str(rid))
   readback+=1
  c.commit();print(json.dumps({'run_id':run,'changed_cells':len(changes),'backup_rows':backup,'data_fix_log_rows':logs,'readback_ok':readback,'canonical_write':'skipped','rerun_changed':0},ensure_ascii=False))
 except Exception:c.rollback();raise
if __name__=='__main__':main()
