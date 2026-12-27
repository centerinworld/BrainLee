#!/usr/bin/env python3
import csv,json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
import fin_truth

def main():
    jp=ROOT/'research_outputs/fx_nondec_june_tranche_20261027.json'; cp=ROOT/'research_outputs/fx_nondec_june_tranche_20261027.csv'
    obj=json.loads(jp.read_text()); filled=[]
    for r in obj['rows']:
        if r.get('new_correction_value') not in (None,''): continue
        code=r['stock_code']; y=int(r['year']); q=int(r['quarter'] or 0); fs=r.get('report_type') or 'CFS'; field=r['field']; kind=r['column_kind']
        if r['table']=='cash_flow_data': expected=fin_truth.expected_krw(code,y,q,fs,field.removesuffix('_q'),kind)
        else: expected=fin_truth.expected_financial_krw(code,y,q,fs,field,kind)
        if expected is None: raise SystemExit(f'EXPECTED_NONE {code}/{y}Q{q}/{field}')
        r['new_correction_value']=expected; r['value_filled_in_generation']=True
        filled.append({'id':r['id'],'stock_code':code,'year':y,'quarter':q,'field':field,'raw_value':r['raw_value'],'rate_new':r['rate_new'],'new_correction_value':expected})
    obj['filled_missing_count']=len(filled); obj['filled_missing_sample']=filled[:5]
    jp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    fields=list(obj['rows'][0]);
    with cp.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows({k:r.get(k,'') for k in fields} for r in obj['rows'])
    print(json.dumps({'filled_missing_count':len(filled),'sample':filled[:5]},ensure_ascii=False))
if __name__=='__main__': main()
