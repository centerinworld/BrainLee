#!/usr/bin/env python3
import csv,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
    jp=ROOT/'research_outputs/fx_nondec_june_tranche_20261027.json'; cp=ROOT/'research_outputs/fx_nondec_june_tranche_20261027.csv'
    obj=json.loads(jp.read_text()); changed=0
    for r in obj['rows']:
        raw=float(r['raw_value']); val=float(r['new_correction_value'])
        actual=val/raw if raw else None
        if actual is not None and r.get('rate_new') != actual: r['rate_new']=actual; changed+=1
    obj['rate_column_note']='rate_new corrected to new_correction_value/raw_value; old report rates removed'
    jp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    fields=list(obj['rows'][0])
    with cp.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows({k:r.get(k,'') for k in fields} for r in obj['rows'])
    print(json.dumps({'rows':len(obj['rows']),'rates_corrected':changed},ensure_ascii=False))
if __name__=='__main__': main()
