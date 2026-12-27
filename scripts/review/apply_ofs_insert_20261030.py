#!/usr/bin/env python3
import argparse,hashlib,json,sys,subprocess,uuid,datetime
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
from data_write_gate import gate_financial_row,upsert_canonical_financial
from scripts.review.scale_guard_20261030 import scale_suspect
from scripts.review._wpaudit_guard import require_approval
INPUT=ROOT/'research_outputs/ofs_fill_candidates_20261030.json';APP='user_approved_20261030_ofs_insert_annual_q4'
FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
def main():
 p=argparse.ArgumentParser();p.add_argument('--build-q4',action='store_true');p.add_argument('--build-q3-manifest',action='store_true');p.add_argument('--q4',action='store_true');p.add_argument('--q4-fix',action='store_true');p.add_argument('--scan-q4-drift',action='store_true');p.add_argument('--scan-report-type',choices=['CFS','OFS'],default='OFS');p.add_argument('--apply',action='store_true');p.add_argument('--approval-ref');p.add_argument('--claude-pass-ref');p.add_argument('--input',type=Path,default=INPUT);p.add_argument('--q4-output',type=Path,default=ROOT/'research_outputs/ofs_q4_candidates_20261030.json');a=p.parse_args(); approval_ref=require_approval(a.apply,a.approval_ref)
 input_path=a.input if a.input.is_absolute() else ROOT/a.input
 blob=input_path.read_bytes();sha=hashlib.sha256(blob).hexdigest();obj=json.loads(blob);rows=obj.get('rows',[])
 if a.build_q3_manifest:
  from fin_norm import dart_key_for_fiscal
  groups=sorted({(str(x['stock_code']),int(x['year'])) for x in rows})
  out=[]
  for code,y in groups:
   by,bq=dart_key_for_fiscal(code,y,3)
   raw=ROOT.parent/'data_raw'/'dart_fnltt'/code/f'{by}_{bq}_OFS.json.gz'
   if raw.exists(): continue
   out.append({'stock_code':code,'year':y,'quarter':3,'fs':'OFS','raw_path':str(raw),'lifecycle':'CANDIDATE','exists':False})
  q={'read_only':True,'source':'ofs_fill_candidates_20261030','keys':len(out),'rows':out}
  (ROOT/'research_outputs/ofs_q3_keys_20261030.json').write_text(json.dumps(q,ensure_ascii=False,indent=2)+'\n')
  print(json.dumps({'mode':'build-q3-manifest','candidate_count':len(out),'output':'research_outputs/ofs_q3_keys_20261030.json'},ensure_ascii=False));return
 q4_mode=a.q4
 if q4_mode:
  q4blob=input_path.read_bytes(); q4obj=json.loads(q4blob); rows=q4obj.get('rows',[]); sha=hashlib.sha256(q4blob).hexdigest()
 c=connect_primary_db(readonly=False,timeout=900)
 before_gate=int(c.execute("SELECT COUNT(*) FROM write_gate_log").fetchone()[0])
 before_fin=int(c.execute("SELECT COUNT(*) FROM financial_data").fetchone()[0])
 fx_codes={str(r[0]) for r in c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
 if a.scan_q4_drift:
  stats=Counter();details=[]
  for code,y,src,field,dbv,annualv in c.execute("""SELECT stock_code,year,data_source,field,value,annual_value FROM (
   SELECT q.stock_code,q.year,q.data_source,'revenue' AS field,q.revenue AS value,(SELECT revenue FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year AND a.quarter=0 AND a.is_annual=true AND a.report_type=q.report_type LIMIT 1) annual_value FROM financial_data q WHERE q.quarter=4 AND q.is_annual=false AND q.report_type=%s
   UNION ALL SELECT q.stock_code,q.year,q.data_source,'operating_profit',q.operating_profit,(SELECT operating_profit FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year AND a.quarter=0 AND a.is_annual=true AND a.report_type=q.report_type LIMIT 1) FROM financial_data q WHERE q.quarter=4 AND q.is_annual=false AND q.report_type=%s
   UNION ALL SELECT q.stock_code,q.year,q.data_source,'net_income',q.net_income,(SELECT net_income FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year AND a.quarter=0 AND a.is_annual=true AND a.report_type=q.report_type LIMIT 1) FROM financial_data q WHERE q.quarter=4 AND q.is_annual=false AND q.report_type=%s
   UNION ALL SELECT q.stock_code,q.year,q.data_source,'total_assets',q.total_assets,(SELECT total_assets FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year AND a.quarter=0 AND a.is_annual=true AND a.report_type=q.report_type LIMIT 1) FROM financial_data q WHERE q.quarter=4 AND q.is_annual=false AND q.report_type=%s
   UNION ALL SELECT q.stock_code,q.year,q.data_source,'total_liabilities',q.total_liabilities,(SELECT total_liabilities FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year AND a.quarter=0 AND a.is_annual=true AND a.report_type=q.report_type LIMIT 1) FROM financial_data q WHERE q.quarter=4 AND q.is_annual=false AND q.report_type=%s
   UNION ALL SELECT q.stock_code,q.year,q.data_source,'total_equity',q.total_equity,(SELECT total_equity FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year AND a.quarter=0 AND a.is_annual=true AND a.report_type=q.report_type LIMIT 1) FROM financial_data q WHERE q.quarter=4 AND q.is_annual=false AND q.report_type=%s
  ) s WHERE value IS NOT NULL""",(a.scan_report_type,)*6).fetchall():
   kind=fin_truth.financial_column_kind({'quarter':4,'is_annual':False},field);exp=fin_truth.expected_financial_fnguide_basis(str(code),int(y),4,a.scan_report_type,field,kind)
   if exp is None: stats['expected_missing']+=1;continue
   if abs(float(dbv)-float(exp))>2_000_000:
    stats['drift']+=1; stats[f'year_{y}']+=1; stats[f'source_{src or "NULL"}']+=1
    pattern='Q4≈annual' if annualv is not None and abs(float(dbv)-float(annualv))<=2_000_000 else 'other';stats[pattern]+=1
  print(json.dumps({'mode':'scan-q4-drift','report_type':a.scan_report_type,'stats':dict(stats)},ensure_ascii=False));c.rollback();return
 if a.q4_fix:
  groups=sorted({(str(x['stock_code']),int(x['year'])) for x in rows});stats=Counter();plan=[]
  protected=('r1','n1','fx','restated','fnguide_direct')
  for code,y in groups:
   for rid,src,field,dbv in c.execute("""SELECT id,data_source,field,value FROM (
    SELECT id,data_source,'revenue' field,revenue value FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS'
    UNION ALL SELECT id,data_source,'operating_profit',operating_profit FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS'
    UNION ALL SELECT id,data_source,'net_income',net_income FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS'
    UNION ALL SELECT id,data_source,'total_assets',total_assets FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS'
    UNION ALL SELECT id,data_source,'total_liabilities',total_liabilities FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS'
    UNION ALL SELECT id,data_source,'total_equity',total_equity FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS'
   ) s WHERE value IS NOT NULL""",(code,y)*6).fetchall():
    kind=fin_truth.financial_column_kind({'quarter':4,'is_annual':False},field);exp=fin_truth.expected_financial_fnguide_basis(code,y,4,'OFS',field,kind)
    if exp is None: stats['expected_missing']+=1;continue
    if abs(float(dbv)-float(exp))<=2_000_000: stats['already_ok']+=1;continue
    if any(t in (src or '').lower() for t in protected): stats['protected']+=1;continue
    plan.append({'id':int(rid),'stock_code':code,'year':y,'field':field,'old_value':dbv,'expected_value':exp,'data_source':src});stats['fixable']+=1
  if not a.apply:
   print(json.dumps({'mode':'q4-fix-dry-run','groups':len(groups),'stats':dict(stats),'planned_cells':len(plan),'db_writes':0},ensure_ascii=False));c.rollback();return
  if a.claude_pass_ref != 'claude_pass_20261031_ofs_fx_batch': raise SystemExit('CLAUDE_PASS_REQUIRED')
  c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103001,));run='ofs_q4_fix_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];logs=readback=0
  try:
   c.execute('CREATE TABLE IF NOT EXISTS financial_data_backup_ofs_q4_fix_20261031 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM financial_data WHERE false')
   for x in plan:
    rid=int(x['id']);f=x['field'];new=float(x['expected_value']);old=c.execute(f'SELECT {f} FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
    c.execute('INSERT INTO financial_data_backup_ofs_q4_fix_20261031 SELECT t.*, %s FROM financial_data t WHERE t.id=%s',(run,rid))
    c.execute(f'UPDATE financial_data SET {f}=%s,data_source=COALESCE(data_source,\'\')||\'+ofs_q4_fix_20261031\',updated_at=CURRENT_TIMESTAMP WHERE id=%s',(new,rid))
    c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f'id={rid}/{f}','OFS Q4 D-6 fix','old='+str(old),'new='+str(new),APP+'; pass='+a.claude_pass_ref,run));logs+=1
    got=c.execute(f'SELECT {f} FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
    if abs(float(got)-new)>0.5: raise SystemExit(f'READBACK_FAIL {rid}')
    readback+=1
   c.commit();print(json.dumps({'mode':'apply','run_id':run,'changed_cells':len(plan),'data_fix_log_rows':logs,'readback_ok':readback,'canonical_write':'skipped'},ensure_ascii=False));return
  except Exception:c.rollback();raise
 if a.build_q4:
  groups=sorted({(str(x['stock_code']),int(x['year'])) for x in rows});out=[];stats=Counter()
  for code,y in groups:
   exists=c.execute("SELECT 1 FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=4 AND is_annual=false AND report_type='OFS' LIMIT 1",(code,y)).fetchone()
   if exists:stats['exists']+=1;continue
   for f in FIELDS:
    kind=fin_truth.financial_column_kind({'quarter':4,'is_annual':False},f)
    v=fin_truth.expected_financial_fnguide_basis(code,y,4,'OFS',f,kind)
    if v is None:stats['expected_missing']+=1;continue
    out.append({'stock_code':code,'year':y,'quarter':4,'is_annual':False,'report_type':'OFS','field':f,'kind':kind,'expected_value':v,'status':'candidate'})
  q={'read_only':True,'db_writes':0,'input_sha256':sha,'rows':out,'stats':dict(stats)};q4_output=a.q4_output if a.q4_output.is_absolute() else ROOT/a.q4_output;q4_output.write_text(json.dumps(q,ensure_ascii=False,indent=2,default=str)+'\n')
  with q4_output.with_suffix('.csv').open('w',newline='') as f:
   import csv;w=csv.DictWriter(f,fieldnames=list(out[0]) if out else ['stock_code']);w.writeheader();w.writerows(out)
  print(json.dumps({'mode':'build-q4','candidates':len(out),'stats':dict(stats),'output':str(q4_output)},ensure_ascii=False));return
 if not rows:raise SystemExit('EMPTY_INPUT')
 counts=Counter();groups=defaultdict(dict);fill_rows=[]
 target_q=4 if q4_mode else 0
 for x in rows:
  if int(x.get('quarter',0)) != target_q: continue
  if q4_mode and int(x.get('quarter',0)) == 4:
   groups[(str(x['stock_code']),int(x['year']))][x['field']]=x; continue
  if x.get('classification')=='fill': fill_rows.append(x)
  elif x.get('classification') in ('insert','already_nonnull'): groups[(str(x['stock_code']),int(x['year']))][x['field']]=x
 counts['fill_cells']=len(fill_rows)
 plan=[]
 for (code,y),rs in groups.items():
  if code in fx_codes:
   counts['fx_hold']+=1;continue
  insert_q=4 if q4_mode else 0; insert_annual=not q4_mode
  exists=c.execute("SELECT id FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND is_annual=%s AND report_type='OFS' LIMIT 1",(code,y,insert_q,insert_annual)).fetchone()
  if exists:counts['exists']+=1;continue
  p={'stock_code':code,'year':y,'quarter':insert_q,'is_annual':insert_annual,'report_type':'OFS','data_source':'dart_ofs_fill_20261030_q4' if q4_mode else 'dart_ofs_fill_20261030'};bad=False
  for f,x in rs.items():
   v=fin_truth.expected_financial_fnguide_basis(code,y,insert_q,'OFS',f,x['kind'])
   if v is None or abs(float(v)-float(x['expected_value']))>2e6:bad=True;break
   if scale_suspect(x.get('current_value'), v): counts['scale_suspect']+=1; bad=True; break
   p[f]=float(v)
  if bad:counts['recompute_mismatch']+=1;continue
  ok,q,reason=gate_financial_row(c,p)
  if not ok:counts['gate_reject']+=1;continue
  plan.append(q)
 counts['planned_rows']=len(plan);counts['planned_cells']=sum(sum(q.get(f) is not None for f in FIELDS) for q in plan)
 if not a.apply:
  c.rollback()
  after_gate=int(c.execute("SELECT COUNT(*) FROM write_gate_log").fetchone()[0])
  after_fin=int(c.execute("SELECT COUNT(*) FROM financial_data").fetchone()[0])
  print(json.dumps({'mode':'dry-run','input_sha256':sha,'approval_ref':APP,'groups':len(groups),'stats':dict(counts),'db_writes':0,'rollback_proof':{'write_gate_log_before':before_gate,'write_gate_log_after':after_gate,'financial_data_before':before_fin,'financial_data_after':after_fin}},ensure_ascii=False))
  return
 print(json.dumps({'mode':'apply','input_sha256':sha,'approval_ref':APP,'q4_mode':q4_mode,'groups':len(groups),'stats':dict(counts)},ensure_ascii=False))
 if not a.claude_pass_ref:raise SystemExit('CLAUDE_PASS_REQUIRED')
 if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0:raise SystemExit('DAILY_JOB_RUNNING')
 c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103001,));run='ofs_insert_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];ids=[];logs=0
 try:
  for q in plan:
   cols=['stock_code','year','quarter','is_annual','report_type','data_source']+[f for f in FIELDS if q.get(f) is not None]
   rid=int(c.execute(f"INSERT INTO financial_data({','.join(cols)},created_at,updated_at) VALUES({','.join(['%s']*len(cols))},CURRENT_TIMESTAMP,CURRENT_TIMESTAMP) RETURNING id",[q[k] for k in cols]).fetchone()[0]);ids.append(rid);upsert_canonical_financial(c,q,source_row_id=rid,decision_reason=APP)
   for f in FIELDS:
    if q.get(f) is not None:c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f"{q['stock_code']}/{q['year']}Q{q['quarter']}/OFS/{f}/id={rid}",'OFS q4 insert' if q4_mode else 'OFS annual insert','old=NULL','new='+str(q[f]),APP+'; pass='+a.claude_pass_ref,run));logs+=1
  for rid,q in zip(ids,plan):
   r=c.execute('SELECT * FROM financial_data WHERE id=%s',(rid,)).fetchone()
   if any(q.get(f) is not None and abs(float(r[f])-float(q[f]))>0.5 for f in FIELDS):raise SystemExit(f'READBACK_FAIL {rid}')
  c.commit();(ROOT/f'research_outputs/{run}_inserted_ids.json').write_text(json.dumps({'run_id':run,'ids':ids},indent=2)+'\n');print(json.dumps({'run_id':run,'inserted_rows':len(ids),'data_fix_log_rows':logs,'readback_ok':len(ids)},ensure_ascii=False))
 except Exception:c.rollback();raise
if __name__=='__main__':main()
