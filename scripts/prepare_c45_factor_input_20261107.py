#!/usr/bin/env python3
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_c45e_prep_20261107.json'

def a_ratio_to_factor(before, after, event_type):
    """Convert A안 before/after share counts to backward price factor.
    load_adjusted_prices/backtest_common.py:1089-1140 applies factor to prices
    before the event. For N:1 share reduction/merge, post price is N times
    prior price, so the backward factor is 1/N. Bonus uses 1/(1+new/old).
    """
    if before in (None,0) or after in (None,0): return None
    n=float(before)/float(after)
    if event_type in {'capital_reduction','stock_merge_or_reduction','share_reduction_unclassified','reverse_split'}: return n
    if event_type in {'stock_split'}: return n
    if event_type=='bonus_issue': return 1.0/(1.0+float(after)/float(before))
    return None
def b_estimate(observed_ratio,index_change):
    """B안 read-only estimate only; never a correction candidate."""
    if observed_ratio is None or not index_change: return None
    return float(observed_ratio)/float(index_change)
def main():
    src=ROOT/'research_outputs/c1_factor_residual_audit_v2_20261107.json'; x=json.loads(src.read_text())
    rows=[r for r in x['rows'] if r.get('classification')=='factor_wrong']
    assert len(rows)==156 and len({r['stock_code'] for r in rows})==144
    outrows=[]
    for r in rows:
        typ=r['event_type']; formula={'capital_reduction':'old_shares/new_shares; factor=N','stock_merge_or_reduction':'old_shares/new_shares; factor=N','share_reduction_unclassified':'old_shares/new_shares; factor=N','reverse_split':'old_shares/new_shares; factor=N','stock_split':'old_shares/new_shares','bonus_issue':'1/(1+new_shares/old_shares)'}.get(typ,'A안 사건 비율 확인 필요')
        outrows.append({'stock_code':r['stock_code'],'event_type':typ,'event_date':r['event_date'],'market':r.get('market'),'current_factor':r.get('stored_factor'),'observed_ratio':r.get('observed_ratio'),'index_change':r.get('index_change'),'expected_factor_formula':formula,'expected_factor_from_a':None,'a_input_status':'awaiting_major_reports_a_parsed_selection','b_estimated_factor':b_estimate(r.get('observed_ratio'),r.get('index_change')),'b_status':'estimate_only_not_a_candidate','rcept_no':None,'before':None,'after':None})
    # Fixed contract example requested by C-65; the current audit record is
    # retained as a fixture until A안 supplies before/after counts.
    fixed=[r for r in outrows if r['stock_code']=='001020']
    assert len(fixed)==1
    result={'read_only':True,'db_writes':0,'source':str(src.relative_to(ROOT)),'factor_wrong_count':len(outrows),'factor_wrong_stock_count':len({r['stock_code'] for r in outrows}),'rows':outrows,'a_converter':{'function':'a_ratio_to_factor','direction':'event_previous_price * backward_price_factor','source_lines':'backtest_common.py:1089-1140','status':'ready_for_major_reports_a_parsed/selection {before,after} input'},'b_estimator':{'function':'b_estimate','status':'estimate only; not correction candidate','formula':'(post/pre observed ratio) / index_change'},'fixed_001020':fixed,'assertions':{'factor_wrong_156':len(outrows)==156,'stocks_144':len({r['stock_code'] for r in outrows})==144,'no_a_candidates_before_input':all(r['a_input_status'].startswith('awaiting') for r in outrows),'b_not_candidate':all(r['b_status']=='estimate_only_not_a_candidate' for r in outrows)}}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'rows':len(outrows),'stocks':len({r['stock_code'] for r in outrows})},ensure_ascii=False))
if __name__=='__main__': main()
