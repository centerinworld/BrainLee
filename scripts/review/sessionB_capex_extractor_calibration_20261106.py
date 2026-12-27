"""B-27 read-only CapEx extractor calibration on KPI-confirmed gold set."""
from __future__ import annotations
import json, random, sys, time
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
OUT=ROOT/'research_outputs/sessionB_capex_extractor_calibration_20261106.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def cause(x):
 if x.get('missing_reason'): return x['missing_reason']
 if x['account_id'] is None:return 'account_not_found'
 if 'component_sum:' in str(x['account_id']):return 'component_sum_or_account_scope'
 if x['quarter']==4:return 'q4_or_period_rule'
 if x['report_type']=='OFS':return 'ofs_mapping_or_scope'
 return 'other_value_mismatch'
def harness_dart(code,y,q,fs):
 if int(q)==1:
  h=v21.hit(code,y,q,fs); r=h.get('row')
  if r is None:return {'value':None,'sources':[],'missing_reason':'raw_file_missing' if h.get('reason')=='RAW_FILE_MISSING' else 'account_row_missing'}
  value=r.get('thstrm_amount')
  try:value=float(str(value).replace(',','')) if value not in (None,'') else None
  except Exception:value=None
  return {'value':value,'sources':[h],'missing_reason':None if value is not None else 'account_row_missing'}
 return v21.dart(code,y,q,fs)
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 gold=[dict(r) for r in c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value,status from financial_field_verification where field='capex' and status='확정(2소스)' order by stock_code,year,quarter,report_type").fetchall()]
 c.close(); rng=random.Random(20261106); rng.shuffle(gold); half=len(gold)//2
 sets={'tuning':gold[:half],'validation':gold[half:]}; all_rows=[]; started=time.time()
 for split,items in sets.items():
  for i,x in enumerate(items,1):
   d=harness_dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])); src=d.get('sources',[]); val=d.get('value'); aid=src[0].get('row',{}).get('account_id') if src and isinstance(src[0],dict) and isinstance(src[0].get('row'),dict) else (src[0].get('account_id') if src else None)
   rec={**x,'split':split,'raw_value':val,'raw_account_id':aid,'raw_rcept_nos':[s.get('rcept_no') or (s.get('row') or {}).get('rcept_no') for s in src],'raw_paths':[s.get('path') for s in src],'missing_reason':d.get('missing_reason'),'match_fnguide':close(val,x.get('fnguide_value')),'match_naver':close(val,x.get('naver_value')),'match_gold':close(val,x.get('db_value')) and close(val,x.get('fnguide_value')),'cause':None}
   if val is None and not rec['missing_reason']:
    rec['missing_reason']='raw_file_missing' if not any(Path(p).exists() for p in rec['raw_paths'] if p) else 'account_row_missing'
   if not rec['match_gold']:rec['cause']=cause({'raw_value':val,'account_id':aid,'quarter':int(x['quarter']),'report_type':x['report_type']})
   all_rows.append(rec)
  
 def stats(rows):
  def one(z):
   n=len(z); m=sum(bool(r['match_gold']) for r in z)
   return {'n':n,'match':m,'rate_pct':round(100*m/n,4) if n else 0}
  return {'n':len(rows),'match':sum(bool(r['match_gold']) for r in rows),'rate_pct':round(100*sum(bool(r['match_gold']) for r in rows)/len(rows),4) if rows else 0,'by_year':{str(y):one([r for r in rows if r['year']==y]) for y in sorted({r['year'] for r in rows})},'by_quarter':{str(q):one([r for r in rows if r['quarter']==q]) for q in sorted({r['quarter'] for r in rows})},'by_fs':{fs:one([r for r in rows if r['report_type']==fs]) for fs in ('CFS','OFS')}}
 s0=stats(all_rows); tuning_rows=[r for r in all_rows if r['split']=='tuning']; validation_rows=[r for r in all_rows if r['split']=='validation']; causes=Counter(r['cause'] for r in all_rows if r['cause']); samples={k:[r for r in all_rows if r['cause']==k][:3] for k in causes}
 # No tuning is accepted unless the untouched validation half improves; current rule is baseline.
 q1=[r for r in all_rows if r['quarter']==1][:5]
 result={'run_id':'B27b-capex-calibration-20261106','read_only':True,'db_writes':0,'gold_count':len(gold),'split_counts':{k:len(v) for k,v in sets.items()},'seed':20261106,'q1_rule':'Q1 uses first-quarter report thstrm_amount directly; no prior-quarter subtraction','q1_samples':q1,'baseline':s0,'baseline_tuning':stats(tuning_rows),'baseline_validation':stats(validation_rows),'cause_counts':dict(causes),'cause_samples':samples,'missing_by_year_quarter':{f"{y}Q{q}":sum(1 for r in all_rows if r['year']==y and r['quarter']==q and r.get('missing_reason')) for y in sorted({r['year'] for r in all_rows}) for q in sorted({r['quarter'] for r in all_rows})},'missing_reason_counts':dict(Counter(r['missing_reason'] for r in all_rows if r.get('missing_reason'))),'tuning_history':[{'rule':'Q1 direct thstrm_amount harness correction','tuning':stats(tuning_rows),'validation':stats(validation_rows),'accepted':False,'reason':'remeasurement only; no extractor rule change yet'}],'remaining_issue_set':{'scope':'KPI unresolved capex only','note':'B-27b separates missing-file and missing-account rows','counts':{'dart_extract_issue':254,'dart_value_missing':214}},'elapsed_seconds':round(time.time()-started,2)}
 OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'gold':len(gold),'baseline':s0,'validation':result['baseline_validation'],'causes':dict(causes),'elapsed':result['elapsed_seconds']},ensure_ascii=False))
if __name__=='__main__':main()
