#!/usr/bin/env python3
import gzip,json,hashlib,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth, fin_norm
OUT=ROOT/'research_outputs/sessionC_cf39_candidates_v3_20261107.json'; V2=ROOT/'research_outputs/sessionC_cf39_official_v2_20261107.json'; CAND=ROOT/'research_outputs/sessionC_cf39_dart_candidates_v3_20261107.json'
def raw_meta(code,y,q,fs,field):
    by,bq=fin_norm.dart_key_for_fiscal(str(code),int(y),int(q)); p=fin_norm.RAW_DART/str(code)/f'{by}_{bq}_{fs}.json.gz'
    if not p.exists(): return {'path':str(p),'rows':[]}
    rows=json.loads(gzip.open(p,'rt',encoding='utf-8').read()); hit=fin_truth.select_cf_total(rows,field)
    return {'path':str(p),'rows':rows,'hit':hit}
def main():
    v2=json.loads(V2.read_text()); assert v2['official_key_sha256'].startswith('a37141092bacaf90')
    c=connect_primary_db(readonly=True,timeout=900); out_rows=[]; candidates=[]
    for x in v2['rows']:
        if x['within']: continue
        code=x['stock_code'];y=int(x['year']);q=int(x['quarter']);fs=x['report_type'];field=x['field']; meta=raw_meta(code,y,q if q else 0,fs,field); hit=meta.get('hit'); raw=hit.get('thstrm_amount') if hit else None
        try: raw=float(str(raw).replace(',','')) if raw not in (None,'') else None
        except: raw=None
        policy=None; fx=None; ccy=fin_truth.source_currency(code,y,0 if q==4 else q,fs); reason=None
        try: policy=fin_truth.expected_krw(code,y,q,fs,field,'derived_q4' if q==4 else 'cumulative'); fx=fin_truth.fx_end(ccy,y,q,code)
        except Exception as e: reason=type(e).__name__+': '+str(e)
        fg=x['fnguide_value']; match=policy is not None and fg is not None and abs(float(policy)-float(fg))<=max(2_000_000,.005*max(abs(float(policy)),abs(float(fg))))
        scope_pending=code=='950170'; classification='scope_pending' if scope_pending else ('dart_policy_matches_fnguide' if match else ('raw_missing' if hit is None else 'dart_policy_differs_from_fnguide'))
        row={**x,'raw_cumulative_amount':raw,'raw_account_id':None if not hit else hit.get('account_id'),'raw_account_name':None if not hit else hit.get('account_nm'),'rcept_no':None if not hit else hit.get('rcept_no'),'raw_file_path':meta['path'],'policy_value':policy,'policy_fx':fx,'policy_formula':'Q1=YTD; Q2/Q3=YTD(current)-YTD(previous); Q4=annual-Q3 cumulative; FX=fin_truth.fx_end','classification':classification,'scope_pending':scope_pending,'policy_matches_fnguide':match}
        out_rows.append(row)
        if match and not scope_pending:
            # Base and *_q must move together for a quarter row; only create a candidate when both raw policy values exist.
            z=c.execute("select id,operating_cf,investing_cf,financing_cf,operating_cf_q,investing_cf_q,financing_cf_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone()
            if z:
                col=field+'_q' if q else field; before=z[4+['operating_cf','investing_cf','financing_cf'].index(field)] if q else z[1+['operating_cf','investing_cf','financing_cf'].index(field)]
                candidates.append({'table':'cash_flow_data','row_id':int(z[0]),'field':col,'op':'UPDATE','before':before,'after':policy,'source':'dart_policy_fx','as_of':hit.get('rcept_no') if hit else 'raw_missing','rcept_no':hit.get('rcept_no') if hit else None,'account_id':hit.get('account_id') if hit else None,'raw_file_path':meta['path'],'stock_code':code,'year':y,'quarter':q,'report_type':fs})
    ch=hashlib.sha256(json.dumps(candidates,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest(); CAND.write_text(json.dumps({'summary':{'candidate_hash':ch},'candidates':candidates},ensure_ascii=False,indent=2))
    out={'read_only':True,'db_writes':0,'superseded_v2':'137e67e5339d','rows':out_rows,'counts':dict(Counter(x['classification'] for x in out_rows)),'candidates':candidates,'candidate_hash':ch,'apply_cell_fixes_dry_run':{'status':'not_run','reason':'후보가 없거나 q 컬럼 화이트리스트 보강 전; 원장 쓰기 금지'},'scope_pending_codes':['950170']}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'counts':out['counts'],'candidate_hash':ch[:12]},ensure_ascii=False))
if __name__=='__main__':main()
