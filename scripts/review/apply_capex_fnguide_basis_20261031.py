#!/usr/bin/env python3
"""CapEx FnGuide-basis applier; dry-run by default, apply requires pass ref."""
import argparse,datetime,hashlib,json,subprocess,uuid
import random
from collections import defaultdict,Counter
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
CAND=ROOT/'research_outputs/capex_fnguide_basis_candidates_20261031.json'
APP='user_approved_20261031_capex_fnguide_basis'; TOL=2_000_000; LOCK=2030103101
def plan(c,rows=None):
 if rows is None:
  rows=c; return ([x for x in rows if x.get('id') is not None and x.get('field') in ('capex','capex_q')], [(x,'ID_MISSING' if x.get('id') is None else 'FIELD_UNSUPPORTED') for x in rows if x.get('id') is None or x.get('field') not in ('capex','capex_q')])
 groups=defaultdict(list); held=Counter(); changes=[]
 for x in rows: groups[x['group_key']].append(x)
 for g,xs in groups.items():
  annual=next((x for x in xs if x['row_kind'] in ('annual','is_annual')),None)
  if not annual: held['NO_ANNUAL_ROW']+=1; continue
  code,y,fs=annual['stock_code'],int(annual['year']),annual['report_type']; fg=float(annual['correction_value'])
  q3=c.execute("SELECT capex,value_type FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=3 AND report_type=%s ORDER BY id DESC LIMIT 1",(code,y,fs)).fetchone()
  if not q3 or q3[0] is None or q3[1] not in ('cumulative','cumulative→derived'): held['Q3_NOT_CUMULATIVE']+=1; continue
  q3src=c.execute("SELECT data_source FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=3 AND report_type=%s ORDER BY id DESC LIMIT 1",(code,y,fs)).fetchone()
  if q3src and any(t in str(q3src[0]).lower() for t in ('dep_fnguide','fnguide')): held['Q3_SOURCE_MIXED']+=1; continue
  q4=c.execute("SELECT id,is_annual,capex,capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=4 AND report_type=%s ORDER BY id",(code,y,fs)).fetchall()
  q0=c.execute("SELECT id,is_annual,capex FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=0 AND report_type=%s ORDER BY id",(code,y,fs)).fetchall()
  if not q4: held['NO_Q4_ROW']+=1; continue
  allrows=[]
  for rid,ann,cur in q0: allrows.append({'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':0,'report_type':fs,'field':'capex','current_value':cur,'correction_value':fg,'row_kind':'annual','group_key':g,'source':'fnguide_basis_capex_ppe'})
  for rid,ann,cur,cq in q4:
   if ann: allrows.append({'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':4,'report_type':fs,'field':'capex','current_value':cur,'correction_value':fg,'row_kind':'annual_copy','group_key':g,'source':'fnguide_basis_capex_ppe'})
   else:
    allrows += [{'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':4,'report_type':fs,'field':'capex','current_value':cur,'correction_value':fg,'row_kind':'derived_q4_cum','group_key':g,'source':'fnguide_basis_capex_ppe'}, {'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':4,'report_type':fs,'field':'capex_q','current_value':cq,'correction_value':fg-float(q3[0]),'row_kind':'derived_q4_q','q3_cumulative':float(q3[0]),'group_key':g,'source':'fnguide_basis_capex_ppe'}]
  q4new=fg-float(q3[0])
  if q4new < 0 or abs(q4new) > abs(fg)*0.6: held['Q4_SANITY']+=1; continue
  if not any(x['row_kind']=='derived_q4_q' for x in allrows): held['NO_DERIVED_Q4']+=1; continue
  changes.extend(allrows)
 # A row may appear in more than one semantic role (for example, a copied Q4
 # row).  Never let two corrections target the same physical cell.
 seen={}; dedup=[]; duplicate_groups=set()
 for x in changes:
  k=(x['table'],int(x['id']),x['field'])
  if k in seen:
   duplicate_groups.add(x['group_key']); continue
  seen[k]=x; dedup.append(x)
 if duplicate_groups:
  held['DUP_TARGET'] += len(duplicate_groups)
  dedup=[x for x in dedup if x['group_key'] not in duplicate_groups]
 changes=dedup
 # Re-read physical cells so reruns are idempotent and drift is group-scoped.
 # A cell already at correction_value is safe to skip; otherwise the candidate
 # snapshot must still match the database before it can be applied.
 actual=[]; drift_groups=set()
 for x in changes:
  row=c.execute(f"SELECT {x['field']} FROM {x['table']} WHERE id=%s",(int(x['id']),)).fetchone()
  if not row:
   drift_groups.add(x['group_key']); continue
  actual_value=row[0]; target=x.get('correction_value')
  if actual_value is not None and target is not None and abs(float(actual_value)-float(target))<=TOL:
   continue
  expected_current=x.get('current_value')
  if expected_current is not None and (actual_value is None or abs(float(actual_value)-float(expected_current))>TOL):
   drift_groups.add(x['group_key']); continue
  actual.append(x)
 if drift_groups:
  held['DRIFT'] += len(drift_groups)
  actual=[x for x in actual if x['group_key'] not in drift_groups]
 changes=actual
 return groups,held,changes
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');ap.add_argument('--claude-pass-ref');a=ap.parse_args()
 if a.apply and not a.claude_pass_ref: raise SystemExit('CLAUDE_PASS_REF_REQUIRED')
 blob=CAND.read_bytes(); rows=json.loads(blob).get('rows',[]); c=connect_primary_db(readonly=not a.apply,timeout=900); groups,held,changes=plan(c,rows)
 sample=[]
 for g in random.Random(20261031).sample(list(groups),min(5,len(groups))):
  sample.append({'group_key':g,'rows':[{'id':x['id'],'field':x['field'],'current_value':x.get('current_value'),'correction_value':x.get('correction_value'),'row_kind':x['row_kind']} for x in changes if x['group_key']==g]})
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','input_sha256':hashlib.sha256(blob).hexdigest(),'groups':len(groups),'held_reasons':dict(held),'planned_changes':len(changes),'by_kind':dict(Counter(x['row_kind'] for x in changes)),'sample_5_groups':sample,'db_writes':0},ensure_ascii=False))
 if not a.apply:return
 if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0: raise SystemExit('DAILY_JOB_RUNNING')
 c.execute('SELECT pg_advisory_xact_lock(%s)',(LOCK,)); run='capex_basis_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6]; logs=0
 try:
  c.execute('CREATE TABLE IF NOT EXISTS cash_flow_data_backup_capex_basis_20261031 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM cash_flow_data WHERE false')
  c.execute('CREATE TABLE IF NOT EXISTS canonical_cashflow_data_backup_capex_basis_20261031 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM canonical_cashflow_data WHERE false')
  for x in changes:
   rid=int(x['id']); f=x['field']; old=c.execute(f'SELECT {f} FROM cash_flow_data WHERE id=%s',(rid,)).fetchone()[0]
   if old is not None and abs(float(old)-float(x['correction_value']))<=TOL: continue
   c.execute('INSERT INTO cash_flow_data_backup_capex_basis_20261031 SELECT t.*, %s FROM cash_flow_data t WHERE t.id=%s',(run,rid))
   c.execute(f"UPDATE cash_flow_data SET {f}=%s,data_source=COALESCE(data_source,'')||' +fnguide_basis_capex_ppe',updated_at=CURRENT_TIMESTAMP WHERE id=%s",(float(x['correction_value']),rid))
   for can in c.execute('SELECT id FROM canonical_cashflow_data WHERE source_row_id=%s',(rid,)).fetchall():
    cid=int(can[0]); cold=c.execute(f'SELECT {f} FROM canonical_cashflow_data WHERE id=%s',(cid,)).fetchone()[0]
    c.execute('INSERT INTO canonical_cashflow_data_backup_capex_basis_20261031 SELECT t.*, %s FROM canonical_cashflow_data t WHERE t.id=%s',(run,cid))
    c.execute(f'UPDATE canonical_cashflow_data SET {f}=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(float(x['correction_value']),cid))
    cans = locals().get('cans',0)+1
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('cash_flow_data',f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{f}/id={rid}",'CapEx FnGuide basis','old='+str(old),'new='+str(x['correction_value']),APP+'; pass='+a.claude_pass_ref,run));logs+=1
  for x in changes:
   v=c.execute(f'SELECT {x["field"]} FROM cash_flow_data WHERE id=%s',(int(x['id']),)).fetchone()[0]
   if v is None or abs(float(v)-float(x['correction_value']))>0.5:
    raise SystemExit(f"READBACK_FAIL table=cash_flow_data id={x['id']} field={x['field']} expected={x['correction_value']} actual={v}")
  c.commit()
 except BaseException:c.rollback();raise
 print(json.dumps({'run_id':run,'changed':logs,'data_fix_log_rows':logs,'canonical_rows':locals().get('cans',0),'readback_ok':logs},ensure_ascii=False))
if __name__=='__main__':main()
