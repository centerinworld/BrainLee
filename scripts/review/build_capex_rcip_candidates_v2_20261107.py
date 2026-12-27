"""B-53: filter four KRW tolerance outliers from the B-51 package."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionB_capex_rcip_candidates_20261107.json'
OUT=ROOT/'research_outputs/sessionB_capex_rcip_candidates_v2_20261107.json'
DROP={('036930',2025,0,'OFS','capex'),('067080',2023,0,'CFS','capex'),('049630',2025,0,'CFS','capex'),('005160',2025,0,'OFS','capex')}
def main():
    x=json.loads(SRC.read_text()); kept=[]; excluded=[]
    for r in x['candidates']:
        key=(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),str(r['field']))
        if key in DROP:
            excluded.append({'key':list(key),'reason':'KRW_ABS_TOLERANCE_GT_2000000','difference':abs(float(r['after'])-float(r['fnguide_value'])),'row':r})
        else:
            z=dict(r); z['period_rule']='annual direct' if int(z['quarter'])==0 else z.get('period_rule'); kept.append(z)
    assert len(kept)==215 and len(kept)+len(excluded)==len(x['candidates'])
    h=hashlib.sha256(json.dumps(kept,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'B53-capex-rcip-v2-20261107','read_only':True,'db_writes':0,'source':str(SRC),'candidates':kept,'excluded_outliers':excluded,'candidate_count':len(kept),'summary':{'candidate_hash':h,'krw_tolerance':'absolute 2,000,000','fx_tolerance':'0.5% only for foreign issuers','period_rule_fix':'annual direct for quarter=0','before_after_source':'cash_flow_data vs fresh R-CIP calculation; FnGuide is validation only'},'rollback_risk':{'scheduler':'scheduler.py:5958-6005 launches scripts/ops/legacy_dart_recollect.py at 00:30','batch':'scheduler.py:2408-2413 launches collect_dart_cashflow_batch.py','legacy_capex':'scripts/ops/legacy_dart_recollect.py:244-299 computes capex from its own _cf_extract and abs(); :493-526 writes capex to cash_flow_data','same_as_rcip':False,'risk':'legacy path does not call fin_truth.select_capex_with_cip_period and can overwrite R-CIP-derived values','default_on_commit_prepared':False,'reason':'operational default remains OFF pending separate approval'}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'candidate_count':215,'excluded':len(excluded),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__':main()
