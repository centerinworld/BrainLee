#!/usr/bin/env python3
"""Read-only D&A source coverage and CF treatment plan for session C."""
import json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

OUT=ROOT/'research_outputs/sessionC_da_cf_20261102.json'
def raw_cf(c, code, y, q, fs, field):
    labels={'operating_cf':('영업활동현금흐름','영업활동으로 인한 현금흐름'),'investing_cf':('투자활동현금흐름','투자활동으로 인한 현금흐름'),'financing_cf':('재무활동현금흐름','재무활동으로 인한 현금흐름')}
    rs=c.execute('select metric_name,account_nm,value,rcept_no from dart_report_items_quarterly where stock_code=%s and fiscal_year=%s and fiscal_quarter=%s and fs_div=%s',(code,y,q,fs)).fetchall()
    for r in rs:
        if any(k in f'{r[0]} {r[1]}' for k in labels[field]): return {'metric_name':r[0],'account_nm':r[1],'value':r[2],'rcept_no':r[3]}
    return None
def main():
    c=connect_primary_db(readonly=True,timeout=900)
    dmiss=c.execute("select stock_code,year,quarter,report_type from financial_field_verification where field='depreciation' and status='미확인(DB 없음)'").fetchall()
    amiss=c.execute("select stock_code,year,quarter,report_type from financial_field_verification where field='depreciation_amortization' and status='미확인(DB 없음)'").fetchall()
    snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null order by fetched_at desc").fetchall()
    source={}; source_component={}
    missing_keys={tuple(x) for x in dmiss}|{tuple(x) for x in amiss}
    for r in snaps:
        k=tuple(r[:4])
        if k in missing_keys and k not in source:
            try: obj=json.loads(r[4])
            except Exception: continue
            dep=obj.get('depreciation') if isinstance(obj,dict) else None
            comps={kk:v for kk,v in (obj.items() if isinstance(obj,dict) else []) if any(t in kk.lower() for t in ('amort','depreciation')) or any(t in kk for t in ('감가','상각','개발비'))}
            if dep is not None: source[k]={'value':dep,'fetched_at':r[5],'source':'financial_source_snapshot.raw_data_json'}
            if comps: source_component[k]=comps
    da_rows=[]
    for k in dmiss:
        t=tuple(k); s=source.get(t); db=c.execute("select id,depreciation,data_source from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",t).fetchone()
        da_rows.append({'stock_code':t[0],'year':int(t[1]),'quarter':int(t[2]),'report_type':t[3],'field':'depreciation','id':int(db[0]) if db else None,'current_value':db[1] if db else None,'data_source':db[2] if db else None,'correction_value':s['value'] if s else None,'backup_target':bool(s),'fnguide_cached':s is not None,'fnguide':s,'reason':'SOURCE_CACHE_VALUE' if s else 'NO_FNGUIDE_CACHE_VALUE'})
    amortization_source_rows=[]
    for k in amiss:
        t=tuple(k); comp=source_component.get(t)
        if comp: amortization_source_rows.append({'stock_code':t[0],'year':int(t[1]),'quarter':int(t[2]),'report_type':t[3],'field':'depreciation_amortization','fnguide_components':comp})
    cf_scope=json.loads((ROOT/'research_outputs/fixed170_treatment_plan_20261031_cf.json').read_text())
    cf_keys={(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type'],x['field']) for x in cf_scope['cells']}
    cf_rows=c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,status,cause from financial_field_verification where field in ('operating_cf','investing_cf','financing_cf')").fetchall()
    exc={tuple(r[:5]):r[5] for r in c.execute("select stock_code,year,quarter,report_type,field,reason_code from financial_field_exception").fetchall()}
    cf=[]
    for r in cf_rows:
        code,y,q,fs,f,db,fg,status,cause=r; k=(code,int(y),int(q),fs,f)
        if k not in cf_keys: continue
        exp=fin_truth.expected_financial_fnguide_basis(code,int(y),int(q),fs,f); raw=raw_cf(c,code,int(y),int(q),fs,f)
        if k in exc: action='예외'; reason=exc[k]
        elif raw and exp is not None and db is not None and abs(float(db)-float(exp))>2_000_000: action='정정 후보'; reason='DART raw/fin_truth 근거와 DB 불일치; scale_guard·그룹검사 필요'
        else: action='판단 불가'; reason='원문·정책 기대값·DB 관계를 추가 확인해야 하며 DB=raw만으로 예외 불가'
        cf.append({'stock_code':code,'year':int(y),'quarter':int(q),'report_type':fs,'field':f,'db':db,'fnguide':fg,'dart_raw':raw,'fin_truth_expected':exp,'action':action,'reason':reason})
    out={'read_only':True,'db_writes':0,'measurement_run':'field_verif_20261102_222523','da':{'user_reported_missing':6146,'current_ledger_depreciation_missing':len(dmiss),'current_ledger_depreciation_amortization_missing':len(amiss),'depreciation_fn_source_cached':sum(x['fnguide_cached'] for x in da_rows),'depreciation_fn_source_absent':sum(not x['fnguide_cached'] for x in da_rows),'amortization_composite_source_cached':len(amortization_source_rows),'amortization_composite_source_absent':len(amiss)-len(amortization_source_rows),'fill_dry_run':{'planned_cashflow_rows':sum(x['fnguide_cached'] for x in da_rows),'planned_financial_rows':0,'batch_size':1000,'source':'fnguide_direct'}},'da_rows':da_rows,'amortization_source_rows':amortization_source_rows,'cf':{'cells':cf,'counts':dict(Counter(x['action'] for x in cf))},'code_evidence':{'collector_row_parser':'collectors/fnguide_financial_collector.py:793,821,845,868','collector_write':'collectors/fnguide_financial_collector.py:1061-1107','legacy_fill':'check_financial_integrity.py:700-748,763-785','gate':'data_write_gate.py:15-20,334-369','reason':'FnGuide parser produces cash_flow_data.depreciation only; no direct financial_data.depreciation_amortization writer is present in the inspected path.'}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'da_rows':len(da_rows),'cf_rows':len(cf),'cf_counts':dict(Counter(x['action'] for x in cf))},ensure_ascii=False))
if __name__=='__main__': main()
