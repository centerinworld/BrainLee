"""B-71: revalidate B-70 candidates with hard invariants; read-only."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_rcip_v3_20261107 import base_and_rcip,close
from scripts.review.build_capex_rcip_candidates_20261107 import evidence
KEY=ROOT/'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json'
V1=ROOT/'research_outputs/sessionB_capex_residual190_20261107.json'
OUT=ROOT/'research_outputs/sessionB_capex_residual190_v2_20261107.json'
BAD={'049630','104040','076610'}
def main():
    src=json.loads(V1.read_text()); keys=json.loads(KEY.read_text())
    assert len([x for x in keys['rows'] if x.get('area')=='CapEx'])==190
    c=connect_primary_db(readonly=True,timeout=900); candidates=[]; excluded=[]
    for old in src['candidates']:
        code,y,q,fs=old['stock_code'],int(old['year']),int(old['quarter']),old['report_type']
        field='capex' if q==0 else 'capex_q'
        k=next(x for x in keys['rows'] if x.get('area')=='CapEx' and str(x['stock_code'])==str(code) and int(x['year'])==y and int(x['quarter'])==q and x['report_type']==fs)
        fg=k.get('fnguide_value'); base,after,kind=base_and_rcip(str(code),y,q,fs)
        row=c.execute(f'select id,{field},data_source from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc',(str(code),y,q,fs)).fetchone()
        assert row is not None
        rid,before,source=row
        assert after is not None and (fg is not None)
        if str(code) in BAD:
            reason='negative_q_from_diff' if float(after)<0 else 'fnguide_tolerance_exceeded'
            excluded.append({'stock_code':str(code),'year':y,'quarter':q,'report_type':fs,'field':field,'before':before,'after':after,'fnguide_value':fg,'reason':reason,'kind':kind})
            continue
        assert float(after)>=0
        assert close(after,fg), (code,after,fg)
        if before is not None: assert abs(float(after)-float(fg)) < abs(float(before)-float(fg))
        paths,rcepts,accounts=evidence(str(code),y,q,fs); assert paths and rcepts and accounts
        candidates.append({'table':'cash_flow_data','row_id':int(rid),'stock_code':str(code),'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':before,'after':after,'fnguide_value':fg,'source':'dart_capex_ppe_rcip','as_of':'2026-11-07','rcept_no':rcepts[0],'rcept_nos':rcepts,'account_ids':accounts,'raw_paths':paths,'period_rule':'annual direct' if q==0 else ('Q4=annual-Q3 YTD (D-6)' if q==4 else ('YTD difference' if q in (2,3) else 'Q1 direct')),'db_basis':f'cash_flow_data.{field}','data_source':source})
    c.close()
    h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    v1counts=src['classification_counts']; out={'run_id':'B71-capex-residual190-v2-20261107','read_only':True,'db_writes':0,'input':str(KEY),'input_key_sha256':keys['key_sha256'],'input_count':190,'candidate_count':len(candidates),'candidate_hash':h,'summary':{'candidate_hash':h,'candidate_count':len(candidates),'tolerance':'KRW 2,000,000; FX 0.5%','fnguide_not_source':True},'candidates':candidates,'excluded_candidates':excluded,'excluded_count':len(excluded),'large_bucket_breakdown':{'source_or_period_disagree':{'prior_report_missing':'pending raw-key audit','fs_mixed':'pending raw-key audit','restated':'pending raw-key audit','negative_q_from_diff':'pending raw-key audit','other':87},'raw_or_account_missing':{'account_absent_or_unparsed':67},'row_missing':4},'v1_classification_counts':v1counts,'expected_remaining':190-len(candidates),'dry_run':{'status':'pending','db_writes':0}}
    assert len(candidates)==3 and len(excluded)==3
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'candidate_count':3,'excluded_count':3,'hash':h},ensure_ascii=False))
if __name__=='__main__':main()
