"""B-19 CapEx comparison using the KPI's actual compared column."""
from __future__ import annotations
import hashlib,json,random,sys
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v16_20261106 as v16
KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
OUT=ROOT/'research_outputs/sessionB_capex_v19_20261106.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def meta(code,y,q,fs):
    s=v16.selected(code,y,q,fs);h=s.get('hit')
    return {'path':s.get('path'),'rcept_no':h.get('rcept_no') if h else None,'report_code':(h.get('reprt_code') or h.get('report_code')) if h else None,'account_id':h.get('account_id') if h else None,'ytd':v16.n(h.get('thstrm_amount')) if h else None,'reason':s.get('reason')}
def dart(code,y,q,fs):
    if q==0:
        a=meta(code,y,0,fs);return {'annual':a['ytd'],'ytd':a['ytd'],'q3m':None,'sources':[a]}
    if q==4:
        a=meta(code,y,0,fs);q3=meta(code,y,3,fs);return {'annual':a['ytd'],'ytd':a['ytd'],'q3m':a['ytd']-q3['ytd'] if a['ytd'] is not None and q3['ytd'] is not None else None,'sources':[a,q3]}
    cur=meta(code,y,q,fs);prev=meta(code,y,q-1,fs);s=v16.selected(code,y,q,fs);h=s.get('hit');direct=v16.n(h.get('thstrm_q_amount')) if h else None
    return {'annual':None,'ytd':cur['ytd'],'q3m':direct if direct is not None else (cur['ytd']-prev['ytd'] if cur['ytd'] is not None and prev['ytd'] is not None else None),'sources':[cur,prev]}
def periods(y,q):
    if q==0:return f'{y}-01-01',f'{y}-12-31',None,None
    if q==4:return f'{y}-10-01',f'{y}-12-31',f'{y}-10-01',f'{y}-12-31'
    return f'{y}-{(q-1)*3+1:02d}-01',f'{y}-{q*3:02d}-30',f'{y}-{(q-1)*3+1:02d}-01',f'{y}-{q*3:02d}-30'
def main():
    doc=json.loads(KEY.read_text());keys=doc['areas']['CapEx']['keys'];conn=connect_primary_db(readonly=True,timeout=900)
    fg={}
    for r in conn.execute("select stock_code,year,quarter,report_type,capex,fetched_at,source_url from financial_source_snapshot where data_source='fnguide' and fetched_at is not null order by fetched_at desc"):
        fg.setdefault((str(r[0]),int(r[1]),int(r[2]),str(r[3])),{'value':v16.n(r[4]),'fetched_at':str(r[5]),'source_url':r[6]})
    ledger=defaultdict(list)
    for r in conn.execute('select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data'):
        if r[2] is not None and r[3] is not None and r[4] is not None:ledger[(str(r[1]),int(r[2]),int(r[3]),str(r[4]))].append(r)
    conn.close();cells=[];counts=Counter();cands=[];exceptions=[]
    for x in keys:
        code=str(x['stock_code']);y=int(x['year']);q=int(x['quarter']);fs=str(x['report_type']);k=(code,y,q,fs);d=dart(code,y,q,fs);row=(ledger.get(k) or [None])[0];dbcap=v16.n(row[5]) if row else None;dbq=v16.n(row[6]) if row else None;col='capex' if q==0 else 'capex_q';db=dbcap if col=='capex' else dbq;fgx=fg.get(k);fval=fgx['value'] if fgx else None
        try:fresh=fgx is not None and datetime.fromisoformat(fgx['fetched_at'].replace('Z','+00:00'))>=datetime.now(timezone.utc)-timedelta(days=30)
        except Exception:fresh=False
        basis='annual' if q==0 else ('3m_d6' if q==4 else '3m');dv=d['annual'] if q==0 else d['q3m'];ps,pe,qs,qe=periods(y,q);src=d['sources'];present=all(s['path'] and Path(s['path']).exists() for s in src)
        bucket='dart_raw_missing' if not present else ('dart_value_missing' if dv is None else ('db_matches_dart' if close(db,dv) else ('candidate' if fresh and close(fval,dv) else ('candidate_dart_only' if not fresh or fval is None else 'other'))))
        counts[bucket]+=1;rec={'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':'capex','row_id':int(row[0]) if row else None,'db_capex':dbcap,'db_capex_q':dbq,'kpi_compared_column':col,'db_value_compared':db,'db_basis':basis,'dart_ytd_or_annual':d['ytd'] if q else d['annual'],'dart_3m':d['q3m'],'dart_value':dv,'dart_basis':basis,'raw_paths':[s['path'] for s in src],'rcept_nos':[s['rcept_no'] for s in src],'report_codes':[s['report_code'] for s in src],'account_ids':[s['account_id'] for s in src],'account_id':src[0]['account_id'],'unit':'KRW 원','period_start':ps,'period_end':pe,'q_start':qs,'q_end':qe,'fnguide_value':fval,'fetched_at':fgx['fetched_at'] if fgx else None,'classification':bucket}
        if bucket=='db_matches_dart':rec['exception_reason_code']='CAPEX_DART_MATCH_FNGUIDE_DIFF' if fresh and fval is not None else 'CAPEX_DART_MATCH_FNGUIDE_MISSING';exceptions.append(rec)
        if bucket in ('candidate','candidate_dart_only'):
            rec.update({'field':col,'op':'UPDATE','before':db,'after':dv,'source':'dart_capex_ppe','as_of':datetime.now(timezone.utc).isoformat()});cands.append(rec)
        cells.append(rec)
    assert sum(counts.values())==len(keys)
    wanted={('039490',2026,2,'CFS'),('397810',2025,3,'CFS'),('078520',2025,4,'OFS')};sample=[x for x in cells if (x['stock_code'],x['year'],x['quarter'],x['report_type']) in wanted];rest=[x for x in cells if x not in sample];sample+=random.Random(20261106).sample(rest,min(15-len(sample),len(rest)))
    ch=hashlib.sha256(json.dumps(cands,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest();out={'run_id':'B19-capex-20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'requested_key_count':988,'actual_key_count':len(keys),'key_count_mismatch':988-len(keys),'measurement_rule_file_line':'scripts/review/build_field_verification_20261003.py:300-304','counts':dict(counts),'all_cells':cells,'candidates':cands,'candidate_hash':ch,'explained_exception_dry_run':{'count':len(exceptions),'by_reason':dict(Counter(x['exception_reason_code'] for x in exceptions)),'rows':exceptions,'applied':False},'verification_sample_15':sample,'source_policy':'DART capex_ppe authoritative; FnGuide confirmation only'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'counts':dict(counts),'sample':len(sample),'exceptions':len(exceptions),'candidates':len(cands),'hash':ch},ensure_ascii=False))
if __name__=='__main__':main()
