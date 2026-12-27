#!/usr/bin/env python3
import json,hashlib,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth,fin_norm
OUT=ROOT/'research_outputs/sessionC_cf39_candidates_v4_20261107.json'
V3=ROOT/'research_outputs/sessionC_cf39_candidates_v3_20261107.json'
TOL=2_000_000
def main():
 v3=json.loads(V3.read_text()); c=connect_primary_db(readonly=True,timeout=900); rows=[]; candidates=[]
 for x in v3['rows']:
  if x['stock_code']=='950170': continue
  code=str(x['stock_code']);y=int(x['year']);q=int(x['quarter']);fs=x['report_type'];field=x['field'];ccy=fin_truth.source_currency(code,y,0 if q==4 else q,fs)
  kind='q3m' if q in (1,2,3) else 'derived_q4'; policy=fin_truth.expected_krw(code,y,q,fs,field,kind)
  paths=[]; raw_cur=None;raw_prev=None;cur_meta={};prev_meta={}
  try:
   by,bq=fin_norm.dart_key_for_fiscal(code,y,q if q else 0); cur_path=fin_norm.RAW_DART/code/f'{by}_{bq}_{fs}.json.gz'; paths.append(str(cur_path))
   if q in (2,3):
    pby,pbq=fin_norm.dart_key_for_fiscal(code,y,q-1); prev_path=fin_norm.RAW_DART/code/f'{pby}_{pbq}_{fs}.json.gz'; paths.append(str(prev_path))
   # raw values and rcept/account evidence via the shared selector
   for label,path,qq in [('current',cur_path,q),('previous',prev_path,q-1) if q in (2,3) else ('none',None,None)]:
    if path and path.exists():
     import gzip
     hit=fin_truth.select_cf_total(json.loads(gzip.open(path,'rt',encoding='utf-8').read()),field)
     val=None if not hit else float(str(hit.get('thstrm_amount')).replace(',',''))
     if label=='current': raw_cur=val;cur_meta=hit or {}
     elif label=='previous': raw_prev=val;prev_meta=hit or {}
  except Exception: pass
  fx=fin_truth.fx_end(ccy,y,0 if q==4 else q,code); expected_fg=x['fnguide_value']; within=policy is not None and expected_fg is not None and abs(float(policy)-float(expected_fg))<=max(TOL,.005*max(abs(float(policy)),abs(float(expected_fg))))
  z=c.execute(f"select id,{field},{field}_q,data_source from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone()
  db=x['db_value']; classification='candidate' if within and (db is None or abs(float(db)-float(policy))>0) else ('raw_or_fg_mismatch' if not within else 'already_equal')
  fiscal_month=fin_norm.fiscal_period.fiscal_month(code)
  if fiscal_month != 12: classification='scope_pending'
  rows.append({**x,'policy_kind':kind,'currency':ccy,'current_raw_cumulative':raw_cur,'previous_raw_cumulative':raw_prev,'current_rcept_no':cur_meta.get('rcept_no'),'previous_rcept_no':prev_meta.get('rcept_no'),'current_account_id':cur_meta.get('account_id'),'previous_account_id':prev_meta.get('account_id'),'raw_file_paths':paths,'policy_value':policy,'operating_fx':fx,'policy_formula':'q2/q3: current YTD×current period-end FX − prior YTD×prior period-end FX; q4: annual−Q3 cumulative','fin_truth_lines':'fin_truth.py:224-243 expected_krw; fin_truth.py:229-236 q3m difference','classification':classification,'fiscal_month':fiscal_month})
  if classification=='candidate' and z:
   candidates.append({'table':'cash_flow_data','row_id':int(z[0]),'field':field+'_q' if q else field,'op':'UPDATE','before':z[2] if q else z[1],'after':policy,'source':'dart_policy_fx','as_of':cur_meta.get('rcept_no'),'rcept_no':cur_meta.get('rcept_no'),'account_id':cur_meta.get('account_id'),'raw_file_path':paths[0],'stock_code':code,'year':y,'quarter':q,'report_type':fs})
   if q in (1,2,3) and raw_cur is not None and fx is not None:
    candidates.append({'table':'cash_flow_data','row_id':int(z[0]),'field':field,'op':'UPDATE','before':z[1],'after':raw_cur*fx,'source':'dart_policy_fx_cumulative','as_of':cur_meta.get('rcept_no'),'rcept_no':cur_meta.get('rcept_no'),'account_id':cur_meta.get('account_id'),'raw_file_path':paths[0],'stock_code':code,'year':y,'quarter':q,'report_type':fs})
 ch=hashlib.sha256(json.dumps(candidates,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
 out={'read_only':True,'db_writes':0,'source_v3':'4f53cda18c2b','rows':rows,'counts':dict(Counter(r['classification'] for r in rows)),'candidates':candidates,'candidate_hash':ch,'apply_cell_fixes_dry_run':{'status':'not_run','reason':'11 q-field whitelist remains unchanged; no candidate-applier change made in this task'},'scope_pending':['950170 4칸','900120 if fiscal_month != 12'],'fx_policy_code':'fin_truth.py:224-243, especially 229-236'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'counts':out['counts'],'hash':ch[:12]},ensure_ascii=False))
if __name__=='__main__':main()
