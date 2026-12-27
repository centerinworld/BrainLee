#!/usr/bin/env python3
"""Read-only row-level H3 audit for reviewed_cell_20261012."""
import csv, gzip, json, subprocess, sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw'/'dart_fnltt'
sys.path[:0]=[str(ROOT),str(ROOT/'scripts/review')]
from db_compat import connect_primary_db
from convert_foreign_currency_20261003 import rates, end
BASES={'operating_cf':'CashFlowsFromUsedInOperatingActivities','investing_cf':'CashFlowsFromUsedInInvestingActivities','financing_cf':'CashFlowsFromUsedInFinancingActivities'}
def raw(code,y,q,fs,base):
    p=RAW/code/f'{y}_{q}_{fs}.json.gz'
    if not p.exists(): return {'missing':str(p)}
    rows=json.loads(gzip.decompress(p.read_bytes())); names=[]
    for x in rows:
        if x.get('account_id'): names.append({'account_id':x.get('account_id'),'account_nm':x.get('account_nm')})
    for want in (base+'ContinuingOperations',base):
        for x in rows:
            if x.get('account_id')=='ifrs-full_'+want and x.get('thstrm_amount') not in ('',None):
                return {'value':float(x['thstrm_amount']),'currency':x.get('currency'),'account_id':x.get('account_id')}
    return {'missing_account':True,'account_list':names[:300]}
def calc(r,field,fx):
    c,y,q,fs=r['stock_code'],int(r['year']),int(r['quarter'] or 0),r.get('report_type') or 'CFS'; base=BASES[field]
    annual=(q in (0,4)); raw_q=0 if annual else q; cur=raw(c,y,raw_q,fs,base)
    prev=raw(c,y,3,fs,base) if q==4 else (raw(c,y,q-1,fs,base) if q in (2,3) else {'value':0,'currency':cur.get('currency')})
    if 'value' not in cur or 'value' not in prev: return {'status':'계산 불가','missing':cur if 'value' not in cur else prev}
    currency=cur.get('currency'); key='JPY100' if currency=='JPY' else currency
    if currency in (None,'KRW') or key not in fx: return {'status':'계산 불가','missing_rate':currency}
    div=100 if currency=='JPY' else 1
    if q==0: value=cur['value']*end(fx[key],y,4)/div
    elif q==4: value=cur['value']*end(fx[key],y,4)/div-prev['value']*end(fx[key],y,3)/div
    else: value=(cur['value']*end(fx[key],y,q)-prev['value']*end(fx[key],y,q-1))/div
    db=r.get(field); diff=None if db is None else db-value
    kind='≈환율배(미환산)' if diff is not None and currency!='KRW' and abs(db-cur['value'])<1 else ('≈누적·3개월 혼동' if q in (2,3,4) and diff is not None and abs(db-cur['value']*end(fx[key],y,raw_q)/div)<2000000 else '기타')
    return {'status':'일치' if diff is not None and abs(diff)<=2000000 else '불일치','mismatch_type':kind if diff is None or abs(diff)>2000000 else None,'currency':currency,'raw':cur['value'],'prev_raw':prev['value'],'rate_current':end(fx[key],y,4 if q in (0,4) else q),'rate_previous':end(fx[key],y,3 if q==4 else (q-1 if q>1 else 1)) if q>1 else 0,'value':value,'db_value':db,'diff':diff}
def main():
    conn=connect_primary_db(timeout=120,readonly=True); fx=rates(); rows=[]
    handoff=json.load(open(ROOT/'research_outputs/fx_cashflow21_hold_split_20261026.json'))
    allowed={int(x['id']) for x in handoff.get('reviewed_rows',[])}
    q="select id,stock_code,year,quarter,report_type,operating_cf,investing_cf,financing_cf,data_source from cash_flow_data where data_source like '%reviewed_cell_20261012%'"
    for r in conn.execute(q).fetchall():
        d=dict(r) if not hasattr(r,'_mapping') else dict(r._mapping)
        if int(d['id']) not in allowed: continue
        for f in BASES: rows.append({'id':d['id'],'stock_code':d['stock_code'],'year':d['year'],'quarter':d['quarter'],'report_type':d['report_type'],'field':f,**calc(d,f,fx)})
    meta={'executed_at':datetime.now().astimezone().isoformat(timespec='seconds'),'git_commit':subprocess.check_output(['git','rev-parse','--short=7','HEAD'],cwd=ROOT,text=True).strip(),'git_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),'db_write':False,'row_count':len(rows)}
    out={'metadata':meta,'rows':rows}; p=ROOT/'research_outputs/fx_reviewed_cell_20261012_rows_20261026.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str));
    cp=ROOT/'research_outputs/fx_reviewed_cell_20261012_rows_20261026.csv'; keys=sorted({k for x in rows for k in x});
    with cp.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=keys); w.writeheader(); w.writerows(rows)
    print(json.dumps({'metadata':meta,'status_counts':{s:sum(x.get('status')==s for x in rows) for s in ('일치','불일치','계산 불가')},'currency_counts':{c:sum(x.get('currency')==c for x in rows) for c in sorted({x.get('currency') for x in rows if x.get('currency')})}},ensure_ascii=False))
if __name__=='__main__': main()
