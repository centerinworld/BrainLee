"""B-44 fresh CapEx residual scan from live KPI, exception, ledger and DART raw."""
import json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
from scripts.review.apply_cell_fixes import candidate_hash
import fin_norm
ROOT=Path(__file__).resolve().parents[2]
def fresh(code,y,q,fs):
    if q==1:
        x=v21.m(code,y,q,fs); return {'value':x['value'],'sources':[x]}
    if q in (2,3):
        a,b=v21.m(code,y,q,fs),v21.m(code,y,q-1,fs)
        return {'value':a['value']-b['value'] if a['value'] is not None and b['value'] is not None else None,'sources':[a,b]}
    return v21.dart(code,y,q,fs)
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def main():
    c=connect_primary_db(readonly=True,timeout=900)
    keys=c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value,status from financial_field_verification where field='capex' and status not like '확정%'").fetchall()
    exc={tuple(r) for r in c.execute('select stock_code,year,quarter,report_type,field from financial_field_exception where field in (\'capex\',\'capex_q\')')}
    led={(str(r[1]),int(r[2]),int(r[3]),str(r[4])):(int(r[0]),r[5],r[6]) for r in c.execute('select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data') if r[2] is not None and r[3] is not None}
    c.close(); rows=[]; cand=[]; exceptions=[]; counts=Counter(); causes=Counter(); q1=Counter()
    for k in keys:
        code,y,q,fs,field,db0,fg,nav,status=tuple(k); code=str(code); y=int(y); q=int(q); fs=str(fs); field='capex' if q==0 else 'capex_q'; key=(code,y,q,fs,field); ledrow=led.get(key); db=ledrow[2] if ledrow else None
        if key in exc: continue
        d=fresh(code,y,q,fs); dv=d['value']; month=fin_norm.fiscal_period.fiscal_month(code)
        if code.startswith('9'): cls='excluded_foreign'
        elif month!=12: cls='excluded_non_december'
        elif key in exc: cls='already_exception'
        elif close(db,fg): cls='already_solved'
        elif dv is None: cls='value_missing_dart'
        elif fg is None: cls='value_missing_fnguide'
        elif close(dv,fg) and ledrow and db!=dv and dv>0: cls='candidate'
        elif close(db,dv): cls='exception'
        else: cls='delta_pattern'
        counts[cls]+=1; q1[cls]+=int(y==2026 and q==1)
        if cls.startswith('value_missing'): causes[cls]+=1
        rec={'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'row_id':ledrow[0] if ledrow else None,'db_value':db,'fnguide_value':fg,'dart_value':dv,'classification':cls,'dart_sources':d['sources'],'current_status':status}
        rows.append(rec)
        if cls=='candidate': cand.append({'table':'cash_flow_data','row_id':ledrow[0],'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':db,'after':dv,'fnguide_value':fg,'source':'dart_capex_ppe','rcept_no':(d['sources'] or [{}])[0].get('rcept_no'),'rcept_nos':[s.get('rcept_no') for s in d['sources']],'account_ids':[s.get('account_id') for s in d['sources']],'formula':'fresh 0803325 operating selector','as_of':'2026-11-07T00:00:00+09:00'})
        if cls=='exception': exceptions.append({'key':'|'.join(map(str,key)),'reason_code':'FNGUIDE_ONLY_DIFF','db_value':db,'dart_value':dv,'fnguide_value':fg,'approved_basis':'D-1 조건부 승인(사용자 10-09)','evidence':{'rcept_nos':[s.get('rcept_no') for s in d['sources']],'account_ids':[s.get('account_id') for s in d['sources']],'formula':'fresh 0803325 operating selector'}})
    assert sum(counts.values())==len(rows)
    out={'run_id':'B44-capex-20261107','read_only':True,'db_writes':0,'input_kpi_cells':len(keys),'live_exception_keys':len(exc),'residual_cells':len(rows),'classification_counts':dict(counts),'classification_sum_assert':sum(counts.values())==len(rows),'value_missing_reasons':dict(causes),'q1_2026_counts':dict(q1),'rows':rows,'candidates':cand,'exceptions':exceptions,'candidate_hash':candidate_hash(cand),'exception_hash':__import__('hashlib').sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'summary':{'candidate_hash':candidate_hash(cand)},'dry_run':{'planned_cells':len(cand),'db_writes':0,'rollback':True},'source_contract':{'kpi':'financial_field_verification, build_field_verification_20261003.py:338-341','fnguide':'financial_field_verification.fnguide_value','dart':'fresh fin_truth selector through sessionB_capex_v21 helper; Q1 direct, Q2/Q3 difference, Q4 D-6'},'prior_b40b_input_not_reused':True}
    (ROOT/'research_outputs/sessionB_capex_v44_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'input':len(keys),'counts':dict(counts),'candidates':len(cand),'exceptions':len(exceptions)},ensure_ascii=False))
if __name__=='__main__':main()
