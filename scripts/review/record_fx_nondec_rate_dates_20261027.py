#!/usr/bin/env python3
import csv,json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
import fin_truth, fin_norm
def main():
    jp=ROOT/'research_outputs/fx_nondec_june_tranche_20261027.json'; cp=ROOT/'research_outputs/fx_nondec_june_tranche_20261027.csv'
    obj=json.loads(jp.read_text())
    for r in obj['rows']:
        code=r['stock_code']; y=int(r['year']); q=int(r['quarter'] or 0); fs=r.get('report_type') or 'CFS'
        source_q=0 if r['column_kind'] in ('annual','derived_q4','is_annual','bs_annual','is_derived_q4') else q
        ccy=fin_truth.source_currency(code,y,source_q,fs)
        end_ym=fin_norm.fiscal_period.period_end(code,y,4 if q in (0,4) else q)
        rate=fin_truth.fx_end(ccy,y,source_q,code=code)
        r['rate_date']=end_ym+'-'+str(__import__('calendar').monthrange(*map(int,end_ym.split('-')))[1]).zfill(2)
        r['rate']=rate; r.pop('rate_new',None)
    obj['rate_column_note']='rate_date and rate are fin_truth fiscal-period-end FX values; ratio is not used'
    jp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    fields=list(obj['rows'][0])
    with cp.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows({k:r.get(k,'') for k in fields} for r in obj['rows'])
    print(json.dumps({'rows':len(obj['rows']),'sample':[{k:r[k] for k in ('id','stock_code','year','quarter','rate_date','rate')} for r in obj['rows'][:5]]},ensure_ascii=False))
if __name__=='__main__': main()
