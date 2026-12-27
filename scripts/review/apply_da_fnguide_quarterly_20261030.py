#!/usr/bin/env python3
"""Quarterly D&A applier; dry-run by default, apply requires an explicit pass ref."""
import argparse,datetime,hashlib,json,subprocess,sys,uuid
from collections import defaultdict,Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
from scripts.review import da_evidence
from write_protection import safe_update
CAND=ROOT/'research_outputs/da_fnguide_quarterly_candidates_20261030.json'; APP='user_approved_20261029_da_pipeline_fnguide_dart_check'; MARK='+fnguide_direct_da_q_20261030'; TOL=2_000_000
BACKUP_TABLES=('financial_data','cash_flow_data','canonical_cashflow_data')
def fg_sanity_fail(x):
 if x['row_kind'] not in ('quarter_3m','quarter_3m_direct_q4'): return False
 fg=x.get('correction_value'); annual=x.get('fg_annual_2025'); year=int(x['year'])
 if year not in (2025,2026) or fg is None or annual is None or float(annual)==0: return True
 ratio=abs(float(fg)/float(annual)) if year==2025 else abs(float(fg)/(float(annual)/4))
 return not (0.05 <= ratio <= 0.6 if year==2025 else 0.25 <= ratio <= 4)
def plan(c,rows):
 groups=defaultdict(list)
 for x in rows: groups[x['group_key']].append(x)
 held=Counter(); changes=[]
 for g,xs in groups.items():
  why=None; already=set()
  q3m={}; cum={}
  for x in xs:
   r=c.execute(f"select {x['field']} from {x['table']} where id=%s",(int(x['id']),)).fetchone()
   if not r: why='ID_MISSING';break
   cur=r[0]
   if x['row_kind'] in ('quarter_3m','quarter_3m_direct_q4'):
    if x.get('correction_value') is not None and float(x['correction_value']) < 0: why='NEGATIVE_DA'; break
    if fg_sanity_fail(x): why='FG_SANITY'; break
    q3m[int(x['quarter'])]=float(x['correction_value']) if x.get('correction_value') is not None else None
   if x['row_kind']=='quarter_cumulative': cum[int(x['quarter'])]=float(x['correction_value']) if x.get('correction_value') is not None else None
   if cur is not None and x.get('correction_value') is not None and abs(float(cur)-float(x['correction_value']))<=TOL: already.add(int(x['id'])); continue
   if (cur is None)!=(x['current_value'] is None) or (cur is not None and abs(float(cur)-float(x['current_value']))>TOL): why='DRIFT';break
  for q,v in cum.items():
   expected=sum(q3m.get(i, 0) for i in range(1,q+1)) if all(q3m.get(i) is not None for i in range(1,q+1)) else None
   if not why and (expected is None or abs(v-expected)>0.5): why='CUM_FAIL'
  if why: held[why]+=1
  else: changes.extend(x for x in xs if int(x['id']) not in already and (x['current_value'] is None or abs(float(x['current_value'])-float(x['correction_value']))>TOL))
 return groups,held,changes
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--claude-pass-ref');p.add_argument('--candidate',type=Path,default=CAND);a=p.parse_args()
 if a.apply and not a.claude_pass_ref: raise SystemExit('CLAUDE_PASS_REF_REQUIRED')
 blob=a.candidate.read_bytes();sha=hashlib.sha256(blob).hexdigest();rows=json.loads(blob).get('rows',[])
 if not rows:
  if a.apply: raise SystemExit('EMPTY_INPUT')
  print(json.dumps({'mode':'dry-run','rows':0,'db_writes':0,'reason':'EMPTY_INPUT'}));return  # gate left nothing eligible: daily dry-run is a no-op, not a failure
 if any(x.get('id') is None for x in rows): raise SystemExit('ID_MISSING')
 c=connect_primary_db(readonly=not a.apply,timeout=900)
 if a.apply:
  if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0: raise SystemExit('DAILY_JOB_RUNNING')
  c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103030,))
 groups,held,changes=plan(c,rows)
 large_examples=[]
 fg_sanity_examples=[]
 for xs in groups.values():
  for x in xs:
   cur=x.get('current_value'); fg=x.get('correction_value')
   if cur is not None and fg is not None and abs(float(cur)-float(fg)) > max(1_000_000_000, abs(float(cur))*0.5):
    large_examples.append({'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'table':x['table'],'field':x['field'],'current_value':cur,'fnguide_value':fg,'data_source':x.get('data_source')})
   if fg_sanity_fail(x):
    fg_sanity_examples.append({'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'field':x['field'],'fnguide_3m':fg,'fg_annual_2025':x.get('fg_annual_2025'),'data_source':x.get('data_source')})
 q4_candidates=sum(1 for x in rows if x.get('year')==2025 and x.get('quarter')==4 and x.get('field')=='depreciation_q')
 q4_planned=sum(1 for x in changes if x.get('year')==2025 and x.get('quarter')==4 and x.get('field')=='depreciation_q')
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','input_sha256':sha,'groups':len(groups),'held_groups':sum(held.values()),'held_reasons':dict(held),'planned_changes':len(changes),'by_kind':dict(Counter(x['row_kind'] for x in changes)),'q4_2025_depreciation_q_candidates':q4_candidates,'q4_2025_depreciation_q_planned_changes':q4_planned,'large_change_examples':large_examples[:10],'fg_sanity_examples':fg_sanity_examples[:10],'db_writes':0},ensure_ascii=False))
 if not a.apply: return
 run='da_direct_q_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10];logs=cans=0
 try:
  for t in BACKUP_TABLES: c.execute(f'CREATE TABLE IF NOT EXISTS {t}_backup_da_direct_20261030 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM {t} WHERE false')
  for x in changes:
   t=x['table'];rid=int(x['id']);f=x['field'];new=float(x['correction_value'])
   old=c.execute(f'SELECT {f} FROM {t} WHERE id=%s',(rid,)).fetchone()[0]
   c.execute(f'INSERT INTO {t}_backup_da_direct_20261030 SELECT t.*, %s FROM {t} t WHERE t.id=%s',(run,rid))
   if f == 'depreciation_amortization':
    checked = da_evidence.guarded_update(
     c, t, rid, field=f, components=x.get('da_components', []),
     current_value=old, candidate_value=new, apply=True,
     approval_ref=a.claude_pass_ref, writer=__name__)
    if not checked.get('write', {}).get('updated'):
     raise SystemExit(f"DA_WRITE_PROTECTED {t} {rid}")
   else:
    safe_update(c, t, rid, {f: new}, approval_ref=a.claude_pass_ref, writer=__name__)
   c.execute(f"UPDATE {t} SET data_source=CASE WHEN COALESCE(data_source,'') LIKE %s THEN data_source ELSE COALESCE(data_source,'')||%s END,updated_at=CURRENT_TIMESTAMP WHERE id=%s",('%'+MARK+'%',' '+MARK,rid))
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',(t,f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['report_type']}/{f}/id={rid}",'D&A FnGuide direct','old='+str(old),'new='+str(new),APP+'; pass='+a.claude_pass_ref,run));logs+=1
   if t=='cash_flow_data' and f=='depreciation':
    for can in c.execute('SELECT id FROM canonical_cashflow_data WHERE source_row_id=%s',(rid,)).fetchall():
     c.execute('INSERT INTO canonical_cashflow_data_backup_da_direct_20261030 SELECT t.*, %s FROM canonical_cashflow_data t WHERE t.id=%s',(run,int(can[0])))
     c.execute('UPDATE canonical_cashflow_data SET depreciation=%s,updated_at=CURRENT_TIMESTAMP WHERE id=%s',(new,int(can[0])));cans+=1
  for x in changes:
   v=c.execute(f"SELECT {x['field']} FROM {x['table']} WHERE id=%s",(int(x['id']),)).fetchone()[0]
   if v is None or abs(float(v)-float(x['correction_value']))>0.5: raise SystemExit(f"READBACK_FAIL {x['table']} {x['id']}")
  c.commit()
 except BaseException: c.rollback();raise
 print(json.dumps({'run_id':run,'changed':len(changes),'data_fix_log_rows':logs,'canonical_rows':cans,'readback_ok':len(changes),'input_sha256':sha},ensure_ascii=False))
if __name__=='__main__': main()
