#!/usr/bin/env python3
import json,math,hashlib,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/c1_factor_residual_audit_v2_20261107.json';OUT=ROOT/'research_outputs/c1_factor_fix_candidates_v2_20261107.json'
PURE={'capital_reduction','stock_merge_or_reduction','reverse_split','stock_split','share_reduction_unclassified','bonus_issue'}
def main():
 d=json.load(open(INP));c=connect_primary_db(readonly=True,timeout=900);cand=[];hold=[];samples=[]
 for r in d['rows']:
  if r['classification'] not in ('factor_wrong','factor_suspect'):continue
  et=r['event_type']; e=c.execute("select id,share_ratio,evidence_rcept_no,evidence_report_name from corporate_action_events where stock_code=%s and event_date=%s and event_type=%s and adjustment_status='factor_confirmed' order by id desc limit 1",(r['stock_code'],r['event_date'],et)).fetchone()
  if et not in PURE or not e or not e[1] or not e[2]: hold.append(dict(r,hold_reason='out_of_scope_or_missing_disclosure'));continue
  factor=1/float(e[1]); corrected=(float(r['observed_ratio'])/factor/float(r['index_change'])) if r.get('index_change') else None
  item={'stock_code':r['stock_code'],'event_date':r['event_date'],'event_type':et,'share_ratio':e[1],'rcept_no':e[2],'report_name':e[3],'observed_price_ratio':r['observed_ratio'],'index_change':r['index_change'],'stored_factor':r['stored_factor'],'corrected_factor':factor,'corrected_residual':corrected}
  if len(samples)<10:samples.append(item)
  if corrected is not None and abs(math.log(corrected))<=math.log(1.05):cand.append({'table':'corporate_action_events','row_id':int(e[0]),'field':'backward_price_factor','before':r['stored_factor'],'after':factor,'source':'dart disclosure','as_of':'2026-11-07','rcept_no':e[2],**item})
  else:hold.append(dict(item,hold_reason='corrected_residual_over_5pct_or_missing_index'))
 h=hashlib.sha256(json.dumps(cand,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest();doc={'read_only':True,'db_writes':0,'scope_input':Counter(r['classification'] for r in d['rows']),'candidate_hash':h,'candidates':cand,'holds':hold,'counts':{'candidate':len(cand),'hold':len(hold),'by_type':dict(Counter(x['event_type'] for x in cand))},'sample_10':samples,'formula_source':'collectors/dart_equity_issue_collector.py:410-411 defines share_ratio=(old_shares+new_shares)/old_shares and bonus factor=1/share_ratio; load_adjusted_prices multiplies pre-event price by factor','apply_cell_fixes_dry_run':'not executed because candidate plan requires exact evidence schema and no approved write','whitelist':'corporate_action_events.backward_price_factor added in apply_cell_fixes.py'};OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'candidate':len(cand),'hold':len(hold),'hash':h[:12]},ensure_ascii=False))
if __name__=='__main__':main()
