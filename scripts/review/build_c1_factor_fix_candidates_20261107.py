#!/usr/bin/env python3
import json,math,hashlib,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/c1_factor_residual_audit_v2_20261107.json';OUT=ROOT/'research_outputs/c1_factor_fix_candidates_20261107.json'
PURE={'capital_reduction','stock_merge_or_reduction','reverse_split','stock_split','share_reduction_unclassified','bonus_issue'}
def main():
 d=json.load(open(INP));c=connect_primary_db(readonly=True,timeout=900);cand=[];hold=[]
 for r in d['rows']:
  if r['classification']!='factor_wrong':continue
  et=r['event_type']
  if et not in PURE:hold.append(dict(r,hold_reason='rights_issue_or_company_split_formula_out_of_scope'));continue
  e=c.execute("select id,stock_code,event_date,share_ratio,evidence_rcept_no,evidence_report_name,source,confidence from corporate_action_events where stock_code=%s and event_date=%s and event_type=%s and adjustment_status='factor_confirmed' order by (case when upper(coalesce(source,'')) like 'DART%' then 0 else 1 end),coalesce(confidence,0) desc,id desc limit 1",(r['stock_code'],r['event_date'],et)).fetchone()
  if not e or not e[3] or not e[4]:hold.append(dict(r,hold_reason='missing_rcept_or_ratio'));continue
  after=1/float(e[3]);ir=r.get('index_change');res=(float(r['observed_ratio'])/after/float(ir)) if ir else None
  if res is None or abs(math.log(res))>math.log(1.05):hold.append(dict(r,hold_reason='corrected_residual_over_5pct',proposed_factor=after,corrected_residual=res));continue
  cand.append({'table':'corporate_action_events','row_id':int(e[0]),'field':'backward_price_factor','before':r['stored_factor'],'after':after,'source':'dart disclosure','as_of':'2026-11-07','rcept_no':e[4],'event_type':et,'stock_code':r['stock_code'],'event_date':r['event_date'],'share_ratio':e[3],'observed_price_ratio':r['observed_ratio'],'index_change':ir,'corrected_residual':res,'report_name':e[5],'evidence_source':e[6]})
 h=hashlib.sha256(json.dumps(cand,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest();out={'read_only':True,'db_writes':0,'candidate_hash':h,'candidates':cand,'holds':hold,'counts':{'candidate':len(cand),'hold':len(hold),'by_event_type':dict(Counter(x['event_type'] for x in cand))},'apply_cell_fixes_whitelist_added':'corporate_action_events.backward_price_factor','dry_run':'not applied; apply_cell_fixes requires a separate plan with summary.candidate_hash','impact_plan':'load_adjusted_prices applies factors at runtime; no stored adjusted-price table invalidation required; rerun affected backtests with new run_id','sample_10':cand[:10]};OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'candidate':len(cand),'hold':len(hold),'hash':h[:12]},ensure_ascii=False))
if __name__=='__main__':main()
