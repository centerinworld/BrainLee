"""B-25: re-evaluate B-24 CapEx candidates after selector hardening."""
from __future__ import annotations
import gzip, hashlib, json, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review import sessionB_capex_v21_20261106 as v21
from scripts.review.sessionB_capex_v23_20261106 import _currency
from scripts.review.apply_cell_fixes import candidate_hash as generic_hash
from db_compat import connect_primary_db
INP=ROOT/'research_outputs/sessionB_capex_v24_20261106.json'; OUT=ROOT/'research_outputs/sessionB_capex_v25_20261106.json'; PLAN=ROOT/'research_outputs/sessionB_capex_v25_apply_input_20261106.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def main():
 d=json.load(open(INP)); hand=json.load(open(ROOT/'research_outputs/within_tol_residual_handoff_20261106.json'))['handoff']['CapEx']; raw=[]; A=[]; B=[]; reasons=Counter()
 base=d.get('candidates',[]); seen={(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field'])) for x in base}
 extras=[x for x in hand.get('remaining_keys',[]) if (str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field'])) not in seen]
 for old in base+extras:
  x=dict(old); code,y,q,fs=str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']); dart=v21.dart(code,y,q,fs); after=dart.get('value'); src=dart.get('sources',[]); paths=list(dict.fromkeys([s.get('path') for s in src if s.get('path')]+x.get('raw_paths',[]))); rcepts=[s.get('rcept_no') for s in src]; aids=[s.get('account_id') for s in src]; fg=x.get('fnguide_value'); match=close(after,fg)
  rec=dict(x); rec.update({'table':'cash_flow_data','field':'capex' if q==0 else 'capex_q','op':'UPDATE','before':x.get('before'),'after':after,'dart_value':after,'fnguide_value':fg,'dart_fnguide_match':match,'source':'dart_capex_ppe','as_of':datetime.now(timezone.utc).isoformat(),'rcept_no':rcepts[0] if rcepts else None,'rcept_nos':rcepts,'account_ids':aids,'formula':('annual: 2023-2024 next-year frmtrm; 2025 thstrm' if q==0 else ('Q4: annual - Q3 YTD D-6' if q==4 else 'YTD current - YTD prior')),'raw_paths_reopened':paths,'unit':_currency(paths),'raw_recalculation':{'sources':src,'ytd':dart.get('ytd'),'q3m':dart.get('q3m')},'row_id':x.get('row_id')})
  if match and (not rec.get('row_id') or not rec.get('rcept_no') or any(v in (None,'') for v in rcepts) or not aids or any(v in (None,'','UNKNOWN') for v in aids)):
   rec['hold_reason']='evidence_missing'; B.append(rec); reasons['hold_evidence_missing']+=1
  else:
   raw.append(rec); (A if match else B).append(rec); reasons['DART_FNGUIDE_MATCH' if match else 'hold_source_disagree']+=1
 # Recheck prior B-24 exception evidence under the hardened selector, without registering anything.
 exc=[]; exc_bad=[]
 for old in d.get('exceptions',[]):
  code,y,q,fs=str(old['stock_code']),int(old['year']),int(old['quarter']),str(old['report_type']); z=v21.dart(code,y,q,fs); ok=close(old.get('db_value'),z.get('value')) and all(z.get('sources',[])) and all(s.get('rcept_no') and s.get('account_id') for s in z.get('sources',[])); (exc if ok else exc_bad).append({'key':[code,y,q,fs,old.get('field')],'db_value':old.get('db_value'),'dart_value':z.get('value'),'rcept_nos':[s.get('rcept_no') for s in z.get('sources',[])],'account_ids':[s.get('account_id') for s in z.get('sources')], 'ok':ok})
 apply_rows=[]; drift=[]; c=connect_primary_db(readonly=True,timeout=900)
 for x in A:
  got=c.execute(f"select {x['field']} from cash_flow_data where id=%s",(x['row_id'],)).fetchone()
  equal=got is not None and ((got[0] is None and x.get('before') is None) or (got[0] is not None and x.get('before') is not None and float(got[0])==float(x['before'])))
  if equal: apply_rows.append(x)
  else: x['hold_reason']='before_drift'; x['current_ledger_value']=got[0] if got else None; drift.append(x)
 c.close(); B.extend(drift); reasons['hold_before_drift']+=len(drift)
 gh=generic_hash(apply_rows); plan={'summary':{'candidate_hash':gh},'candidates':apply_rows}; PLAN.write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n')
 out={'run_id':'B25-capex-20261106','read_only':True,'db_writes':0,'source_run_id':d.get('run_id'),'source_candidate_count':len(raw),'within_tol_residual_added':len(extras),'candidate_A_count':len(apply_rows),'hold_B_count':len(B),'A_candidates':apply_rows,'B_hold_source_disagree':B,'exception_recheck':{'ok':len(exc),'failed':len(exc_bad),'rows':exc+exc_bad},'classification_counts':dict(reasons),'apply_cell_fixes_input':str(PLAN.relative_to(ROOT)),'apply_cell_fixes_candidate_hash':gh,'apply_dry_run':{'pending':True,'command':f'venv/bin/python scripts/review/apply_cell_fixes.py {PLAN.relative_to(ROOT)} --candidate-hash {gh[:12]} --approval-ref capex_dart_20261106_v25','db_writes':0},'candidate_hash':hashlib.sha256(json.dumps(apply_rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'exception_hash':hashlib.sha256(json.dumps([x for x in exc if x['ok']],ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'exceptions_untouched':True}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'A':len(A),'B':len(B),'exception_ok':len(exc),'exception_failed':len(exc_bad),'generic_hash':gh,'candidate_hash':out['candidate_hash']},ensure_ascii=False))
if __name__=='__main__':main()
