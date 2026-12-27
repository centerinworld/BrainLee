#!/usr/bin/env python3
"""Read-only evidence builder for daily restatement consistency."""
from __future__ import annotations
import csv,json,sys
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

FIELDS=('revenue','operating_profit','net_income'); OUT=ROOT/'research_outputs'
def main():
    c=connect_primary_db(timeout=900,readonly=True)
    fx={str(r[0]) for r in c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
    rows=[dict(r) for r in c.execute("SELECT * FROM financial_data WHERE year BETWEEN 2021 AND 2025 ORDER BY stock_code,year,quarter,id").fetchall()]
    by={(str(r['stock_code']),int(r['year']),int(r.get('quarter') or 0),str(r.get('report_type') or 'CFS')):r for r in rows}
    groups=[]; candidates=[]; holds=[]
    for (code,y,q,fs), annual in list(by.items()):
        if q!=0 or code in fx or not annual.get('is_annual'): continue
        fields=[]
        for f in FIELDS:
            ar=fin_truth.expected_financial_restated_krw(code,y,0,fs,f,'is_annual')
            if ar is None or annual.get(f) is None or abs(float(annual[f])-float(ar))>2e6: continue
            qs=[fin_truth.expected_financial_restated_krw(code,y,x,fs,f,'is_quarter') for x in (1,2,3)]
            if None in qs:
                holds.append({'stock_code':code,'year':y,'fs':fs,'field':f,'reason':'NEXT_YEAR_QUARTER_RAW_MISSING'}); continue
            qrows=[by.get((code,y,x,fs)) for x in (1,2,3)]; mismatch=any(r is None or r.get(f) is None or abs(float(r[f])-float(v))>2e6 for r,v in zip(qrows,qs))
            if mismatch:
                q4=fin_truth.expected_financial_restated_krw(code,y,4,fs,f,'is_derived_q4'); q4row=by.get((code,y,4,fs))
                fields.append(f)
                for x,v in zip((1,2,3),qs):
                    rr=by.get((code,y,x,fs));
                    if rr and rr.get(f) is not None and abs(float(rr[f])-float(v))>2e6: candidates.append({'id':rr.get('id'),'stock_code':code,'year':y,'quarter':x,'fs':fs,'field':f,'current_value':rr.get(f),'correction_value':v,'basis':'restated','status':'dry_run'})
                if q4row and q4 is not None and q4row.get(f) is not None and abs(float(q4row[f])-float(q4))>2e6: candidates.append({'id':q4row.get('id'),'stock_code':code,'year':y,'quarter':4,'fs':fs,'field':f,'current_value':q4row.get(f),'correction_value':q4,'basis':'restated','status':'dry_run'})
        if fields: groups.append({'stock_code':code,'year':y,'fs':fs,'fields':fields})
    c.close(); stem='restated_daily_mixed_7d_20261028'
    (OUT/(stem+'.json')).write_text(json.dumps({'read_only':True,'groups':groups,'candidates':candidates,'holds':holds,'summary':{'groups':len(groups),'fields':sum(len(x['fields']) for x in groups),'candidate_cells':len(candidates),'holds':len(holds)},'generated_at':datetime.now().isoformat()},ensure_ascii=False,indent=2)+'\n')
    with (OUT/(stem+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['id','stock_code','year','quarter','fs','field','current_value','correction_value','basis','status']); w.writeheader(); w.writerows(candidates)
    print(json.dumps({'groups':len(groups),'candidate_cells':len(candidates),'holds':len(holds),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
