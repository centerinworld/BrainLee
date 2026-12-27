"""B-24 read-only CapEx reclassification using the B-23 raw rules."""
from __future__ import annotations
import gzip, hashlib, json, sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
from scripts.review.sessionB_capex_v23_20261106 import candidate_exclusion
KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
V23=ROOT/'research_outputs/sessionB_capex_v23_20261106.json'
OUT=ROOT/'research_outputs/sessionB_capex_v24_20261106.json'
QUEUE=ROOT/'research_outputs/dart_fetch_queue_capex_20261107.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def currency(paths):
 for p in paths:
  try:
   rows=json.loads(gzip.decompress(Path(p).read_bytes())); vals=[r.get('currency') for r in rows if r.get('currency')]
   if vals:return vals[0]
  except Exception: pass
 return None
def main():
 k=json.load(open(KEY)); keys=k['areas']['CapEx']['keys']; v23=json.load(open(V23)); applied={tuple((str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field']))) for x in v23['candidates']}
 c=connect_primary_db(readonly=True,timeout=900)
 exc={tuple((str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4]))) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field in ('capex','capex_q')").fetchall()}
 rows=[]; counts=Counter(); queue=[]
 for q in keys:
  code,y,quarter,fs=str(q['stock_code']),int(q['year']),int(q['quarter']),str(q['report_type']); key=(code,y,quarter,fs,'capex')
  if key in exc or key in applied: counts['pre_excluded_exception_or_applied']+=1; continue
  d=v21.dart(code,y,quarter,fs); src=d.get('sources',[]); paths=list(dict.fromkeys([s.get('path') for s in src if s.get('path')])); dv=d.get('value'); unit=currency(paths); ps,pe=v21.fiscal_period(code,y,quarter)
  row=c.execute("select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id limit 1",(code,y,quarter,fs)).fetchone(); col='capex' if quarter==0 else 'capex_q'; db=row[1] if row else None; db=db if col=='capex' else (row[2] if row else None)
  reason=None
  if code.startswith('9'): reason='excluded_foreign_listing'
  elif pe>date.today().isoformat(): reason='excluded_future_period'
  else:
   try:
    if int(v21.fin_norm.fiscal_period.fiscal_month(code))!=12: reason='excluded_non_december_fiscal_year'
   except Exception: reason='excluded_fiscal_year_unverified'
  if reason is None and not src: reason='dart_raw_missing'
  elif reason is None and dv is None: reason='dart_value_missing'
  elif reason is None:
   reason=candidate_exclusion(db,dv,unit,[s.get('rcept_no') for s in src])
   if reason: reason='excluded_'+reason
   elif close(db,dv): reason='db_matches_dart'
   else: reason='candidate'
  evidence_rcepts=[s.get('rcept_no') for s in src]; evidence_accounts=[s.get('account_id') for s in src]
  if reason in ('candidate','db_matches_dart') and (not row or not evidence_rcepts or any(v in (None,'') for v in evidence_rcepts) or not evidence_accounts or any(v in (None,'','UNKNOWN') for v in evidence_accounts)):
   reason='dart_value_missing_evidence'
  rec=dict(q); rec.update({'row_id':row[0] if row else None,'field':col,'db_value':db,'dart_value':dv,'rcept_nos':evidence_rcepts,'account_ids':evidence_accounts,'formula':('annual / policy frmtrm' if quarter==0 else ('annual - Q3 YTD (D-6)' if quarter==4 else 'YTD current - YTD prior')),'unit':unit,'period_start':ps,'period_end':pe,'q_start':ps if quarter else None,'q_end':pe if quarter else None,'classification':reason,'raw_paths':paths,'source':'dart_capex_ppe','as_of':datetime.now(timezone.utc).isoformat()})
  rows.append(rec); counts[reason]+=1
  if reason=='dart_raw_missing': queue.append({'stock_code':code,'year':y,'quarter':quarter,'report_type':fs,'reason':'RAW_FILE_MISSING','expected_api_calls':1})
 c.close(); assert sum(v for k,v in counts.items() if k!='pre_excluded_exception_or_applied')==len(rows), (dict(counts),len(rows))
 candidates=[r for r in rows if r['classification']=='candidate']; exceptions=[r for r in rows if r['classification']=='db_matches_dart']
 for r in candidates+exceptions: assert r['row_id'] is not None and r['rcept_nos'] and all(r['rcept_nos']) and r['account_ids'] and all(r['account_ids'])
 old={}; cross=Counter()
 try:
  ov=json.load(open(ROOT/'research_outputs/sessionB_capex_v21_20261106.json'))
  old=Counter(x.get('classification') or x.get('reason') for x in ov.get('all_cells',[]) if x.get('stock_code'))
  new_by_key={(x['stock_code'],x['year'],x['quarter'],x['report_type']):x['classification'] for x in rows}
  for x in ov.get('all_cells',[]):
   k0=(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']))
   cross[(x.get('classification') or x.get('reason') or 'unknown',new_by_key.get(k0,'pre_excluded_exception_or_applied'))]+=1
 except Exception: pass
 plan={'mode':'dry-run','applier':'apply_capex_dart_v23_20261106.py (B-23a guards; input hash differs, no apply executed)','targets':len(candidates),'backup_table':'cash_flow_data_backup_capex_v24_20261106','transaction':'single transaction; before drift; backup; readback; data_fix_log; rollback on failure','assertions':{'candidate_rows':len(candidates),'row_ids_present':True,'raw_evidence_present':True,'db_writes':0}}
 payload={'run_id':'B24-capex-20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'input_kpi_count':len(keys),'excluded_before_scan':counts.get('pre_excluded_exception_or_applied',0),'classification_counts':dict(counts),'exceptions':exceptions,'candidates':candidates,'dart_fetch_queue':queue,'previous_v21_reason_crosswalk':dict(old),'v21_to_v24_crosswalk':{f'{a} -> {b}':n for (a,b),n in cross.items()},'apply_dry_run_plan':plan,'dry_run_output':{'planned_changes':len(candidates),'exception_rows':len(exceptions),'held_or_excluded':len(rows)-len(candidates)-len(exceptions),'db_writes':0},'candidate_hash':hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'exception_hash':hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
 OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n'); QUEUE.write_text(json.dumps({'run_id':'B24-capex-20261106','queue':queue},ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'kpi':len(keys),'excluded_pre':counts.get('pre_excluded_exception_or_applied',0),'counts':dict(counts),'candidates':len(candidates),'exceptions':len(exceptions),'candidate_hash':payload['candidate_hash'],'exception_hash':payload['exception_hash']},ensure_ascii=False))
if __name__=='__main__':main()
