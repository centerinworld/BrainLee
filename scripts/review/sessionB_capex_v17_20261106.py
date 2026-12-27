"""B-17 CapEx DART-period validation and approval dry-run; no ledger writes."""
from __future__ import annotations
import hashlib,json,sys
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
import fin_norm
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v16_20261106 as v16

KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261104_080533.json'
OUT=ROOT/'research_outputs/sessionB_capex_v17_20261106.json'

def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def raw_meta(code,y,q,fs,memo):
    s=v16.selected(code,y,q,fs); h=s.get('hit')
    return {'path':s.get('path'),'rcept_no':h.get('rcept_no') if h else None,'report_code':(h.get('reprt_code') or h.get('report_code')) if h else None,'account_id':h.get('account_id') if h else None,'account_nm':h.get('account_nm') if h else None,'raw':v16.n(h.get('thstrm_amount')) if h else None,'reason':s.get('reason')}
def add_period(rec,code,y,q,fs,memo):
    if q==0:
        a=raw_meta(code,y,0,fs,memo); rec.update({'period_start':f'{y}-01-01','period_end':f'{y}-12-31','q_start':None,'q_end':None,'dart_formula':'annual thstrm_amount','source_rcept_no':a['rcept_no'],'source_report_code':a['report_code'],'account_id':a['account_id'],'raw_path':a['path']}); return a['raw'],a
    if q==4:
        a=raw_meta(code,y,0,fs,memo); q3=raw_meta(code,y,3,fs,memo); val=a['raw']-q3['raw'] if a['raw'] is not None and q3['raw'] is not None else None
        rec.update({'period_start':f'{y}-10-01','period_end':f'{y}-12-31','q_start':f'{y}-10-01','q_end':f'{y}-12-31','dart_formula':'annual thstrm_amount - Q3 YTD thstrm_amount','source_rcept_no':a['rcept_no'],'q3_source_rcept_no':q3['rcept_no'],'source_report_code':a['report_code'],'q3_report_code':q3['report_code'],'account_id':a['account_id'] or q3['account_id'],'raw_path':a['path'],'q3_raw_path':q3['path']}); return val,{'annual':a,'q3':q3}
    cur=raw_meta(code,y,q,fs,memo); prev=raw_meta(code,y,q-1,fs,memo); val=cur['raw']-prev['raw'] if cur['raw'] is not None and prev['raw'] is not None else None
    rec.update({'period_start':f'{y}-01-01','period_end':f'{y}-{q*3:02d}-30','q_start':f'{y}-{(q-1)*3+1:02d}-01','q_end':f'{y}-{q*3:02d}-30','dart_formula':'current YTD thstrm_amount - prior YTD thstrm_amount','source_rcept_no':cur['rcept_no'],'prior_source_rcept_no':prev['rcept_no'],'source_report_code':cur['report_code'],'prior_report_code':prev['report_code'],'account_id':cur['account_id'],'raw_path':cur['path'],'prior_raw_path':prev['path']})
    return val,{'current':cur,'prior':prev}
def quota():
    p=ROOT/'.api_quota_state.json'
    try:
        d=json.loads(p.read_text()); x=d.get('DART',{}); return {'state_file':str(p),'today':x.get('today'),'count_today':x.get('count_today'),'key_counts':x.get('key_counts',{}),'callers':x.get('callers',{}),'reset':'date rollover in api_rate_limiter._ApiState.reset_if_new_day; no key change'}
    except Exception as e: return {'error':type(e).__name__+':'+str(e)}
def main():
    v16.main(); base=json.loads(v16.OUT.read_text())
    conn=connect_primary_db(readonly=True,timeout=900); rows={}
    for r in conn.execute('select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data'):
        if r[2] is not None and r[3] is not None and r[4] is not None: rows.setdefault((str(r[1]),int(r[2]),int(r[3]),str(r[4])),[]).append(r)
    conn.close(); memo={}; counts=Counter(); exc=[]; cand=[]; dart_only=[]; allcells=[]; q4holds=[]
    for rec0 in base['all_cells']:
        code=str(rec0['stock_code']); y=int(rec0['year']); q=int(rec0['quarter']); fs=str(rec0['report_type']); k=(code,y,q,fs); rec=dict(rec0)
        dv,meta=add_period(rec,code,y,q,fs,memo); rec['dart_value']=dv; rec['period_validated']=q==0 or (meta.get('annual',meta.get('current')) is not None)
        db=rec.get('db_value'); fg=rec.get('fnguide_value'); fresh=fg is not None and rec.get('fetched_at') is not None
        if rec0['classification']=='dart_raw_missing': bucket='dart_raw_missing'
        elif dv is None: bucket='dart_value_missing'; rec['reason']=rec.get('reason') or 'PERIOD_VALUE_MISSING'
        elif q==4 and meta.get('annual',{}).get('raw') is not None and close(db,meta['annual']['raw']) and not close(db,dv):
            bucket='db_q4_holds_annual'; rec['reason']='Q4_DB_EQUALS_ANNUAL_NOT_D6'; q4holds.append(rec)
        elif close(db,dv): bucket='db_matches_dart'
        elif fresh and close(fg,dv): bucket='candidate'
        elif not fresh: bucket='candidate_dart_only'
        else: bucket='other'; rec['reason']='DART_FNGUIDE_MISMATCH'
        rec['classification']=bucket; counts[bucket]+=1
        if bucket=='db_matches_dart':
            rec['exception_reason_code']='CAPEX_DART_MATCH_FNGUIDE_DIFF' if fresh else 'CAPEX_DART_MATCH_FNGUIDE_MISSING'; rec['approved_basis']='DART capex_ppe 3-month-period validated; FnGuide confirmation only'; rec['applied']=False; exc.append(rec)
        elif bucket in ('candidate','candidate_dart_only','db_q4_holds_annual'):
            rr=rows.get(k,[]); rec['row_id']=int(rr[0][0]) if rr else None; rec.update({'field':'capex_q' if q in (1,2,3,4) else 'capex','op':'UPDATE','before':db,'after':dv,'unit':'KRW 원','source':'dart_capex_ppe','as_of':datetime.now(timezone.utc).isoformat()}); (cand if bucket=='candidate' else dart_only).append(rec)
        allcells.append(rec)
    assert sum(counts.values())==988
    ch=hashlib.sha256(json.dumps(cand+dart_only,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    out={'run_id':'B17-capex-20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'input_sha256':hashlib.sha256(KEY.read_bytes()).hexdigest(),'counts':dict(counts),'all_cells':allcells,'explained_exception_dry_run':{'count':len(exc),'by_reason':dict(Counter(x['exception_reason_code'] for x in exc)),'rows':exc,'applied':False},'dart_candidates':cand+dart_only,'candidate_hash':ch,'candidate_counts':{'with_fnguide':len(cand),'dart_only_or_q4':len(dart_only)},'period_assertions':{'all_quarter_cells_have_q_period_rule':all(x['quarter']==0 or x.get('dart_formula') for x in allcells),'q4_formula':'annual - Q3 YTD; source rcept_no recorded','q2_q3_formula':'current YTD - prior YTD; both source rcept_no recorded'},'q4_holds_annual':q4holds,'pit_cross_tab':base.get('pit_cross_tab',{}),'dart_error_retry':base.get('dart_error_retry',{}),'dart_quota':quota(),'diagnosis_20':base.get('diagnosis_20',[])}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'counts':dict(counts),'exceptions':len(exc),'candidates':len(cand),'dart_only_or_q4':len(dart_only),'candidate_hash':ch},ensure_ascii=False))
if __name__=='__main__': main()
