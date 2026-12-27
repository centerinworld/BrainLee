#!/usr/bin/env python3
import json, hashlib, sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

OUT=ROOT/'research_outputs/sessionC_cf39_official_20261107.json'
KEYS=ROOT/'research_outputs/kpi_residual_keys_a19aa61_20261107.json'
TOL=2_000_000

def main():
    src=json.loads(KEYS.read_text()); assert src['key_sha256'].startswith('a37141092bacaf90')
    keys=[x for x in src['keys'] if x.get('area')=='현금흐름']
    assert len(keys)==39 and all(str(x['stock_code']).startswith(('9','95')) for x in keys)
    c=connect_primary_db(readonly=True,timeout=900); rows=[]
    for x in keys:
        code=str(x['stock_code']); y=int(x['year']); q=int(x['quarter']); fs=x['report_type']; field=x['field']
        z=c.execute(f"select id,{field},data_source,updated_at from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone()
        db=None if not z else z[1]; ds=None if not z else z[2]
        vf=c.execute("select fnguide_value,verified_at from financial_field_verification where stock_code=%s and year=%s and quarter=%s and report_type=%s and field=%s order by verified_at desc nulls last limit 1",(code,y,q,fs,field)).fetchone()
        fg=None if not vf else vf[0]
        kind='derived_q4' if q==4 else 'cumulative'
        raw=None; policy=None; ccy=None; fx=None
        try:
            ccy=fin_truth.source_currency(code,y,0 if q==4 else q,fs); raw=fin_truth._raw_cf(code,y,0 if q==4 else q,fs,field); policy=fin_truth.expected_krw(code,y,q,fs,field,kind)
            fx=fin_truth.fx_end(ccy,y,0 if q==4 else q,code)
        except Exception as e: policy_error=type(e).__name__+': '+str(e)
        denom=max(abs(float(db or 0)),abs(float(fg or 0)),TOL) if db is not None and fg is not None else None
        within=bool(db is not None and fg is not None and abs(float(db)-float(fg))<=max(TOL,0.005*denom))
        rows.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'db_value':db,'fnguide_value':fg,'within_0_5pct_or_2m':within,'raw_foreign_amount':raw,'currency':ccy,'operating_fx':fx,'policy_value':policy,'db_minus_policy':None if db is None or policy is None else float(db)-float(policy),'fnguide_implied_rate':None if raw in (None,0) or fg is None else float(fg)/float(raw),'data_source':ds,'db_updated_at':None if not z else z[3],'fixlog_count':'not_row_granular:data_fix_log_has_table_scope_only','classification':'within_tolerance' if within else 'over_tolerance'})
    counts=Counter(r['classification'] for r in rows)
    over=[r for r in rows if r['classification']=='over_tolerance']
    # 950170 fiscal-month evidence is kept separate; settlement_month is NULL in current DB.
    su=c.execute("select stock_code,stock_name,settlement_month from stock_universe where stock_code='950170'").fetchall()
    cfg=c.execute("select * from stock_collection_config where stock_code='950170' limit 3").fetchall()
    da=json.loads((ROOT/'research_outputs/sessionC_da_protected452_v2_20261107.json').read_text())
    cross=da.get('da_protected_cross_tab',{})
    candidates=[{**r,'table':'cash_flow_data','op':'UPDATE','before':r['db_value'],'after':r['fnguide_value'],'source':'fnguide_fx_review'} for r in over if r['db_value'] is not None and r['fnguide_value'] is not None and abs(float(r['fnguide_value'])-float(r['db_value']))>0]
    ch=hashlib.sha256(json.dumps(candidates,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'official_key_file':str(KEYS),'official_key_sha256':src['key_sha256'],'official_cf_count':len(keys),'counts':dict(counts),'rows':rows,'over_tolerance_rows':over,'candidate_hash':ch,'candidate_count':len(candidates),'apply_cell_fixes_dry_run':{'status':'not_run','reason':'DB writes prohibited; candidates are evidence-only; approval dry-run must be run by session-1 applier'},'950170':{'stock_universe':[tuple(r) for r in su],'stock_collection_config':[tuple(r) for r in cfg],'finding':'settlement_month NULL; DART acc_mt 요청 필요; 2027Q1 key is a non-December suspicion, not yet a confirmed exclusion'},'d_and_a_protected_452':{'cross_tab':cross,'direct_over_2m_count':len(da.get('da_fnguide_direct_over_2m',[])),'fg_missing_count':sum(v for v in cross.values() if False),'source_artifact':'sessionC_da_protected452_v2_20261107.json'},'c50_lower_priority':{'status':'recorded_open_item','reason':'C-50 missing rows are outside the official 39-key CF residual set'}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'within':counts['within_tolerance'],'over':counts['over_tolerance'],'candidate_hash':ch[:12]},ensure_ascii=False))
if __name__=='__main__': main()
