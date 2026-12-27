#!/usr/bin/env python3
"""Classify restatement candidates and compare current/new values with FnGuide."""
from __future__ import annotations
import csv,json,sys,random
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/'scripts/review'))
import fin_norm
from compare_db_vs_fnguide_raw_20261003 import parse_code, close
SRC=ROOT/'research_outputs/restated_daily_mixed_7d_20261028.json'; OUT=ROOT/'research_outputs'
def main():
    data=json.loads(SRC.read_text()); out=[]; fgcache={}; counts=Counter()
    for r in data['candidates']:
        code=str(r['stock_code']); y=int(r['year']); q=int(r['quarter']); fs=str(r['fs']); f=r['field']; cur=r['current_value']; new=r['correction_value']
        original=fin_norm.raw(code,y,0 if q in (0,4) else q,fs,f)
        if q in (1,2,3) and original is not None and cur is not None and abs(float(cur)-float(original))<=2e6 and new is not None and abs(float(new)-float(original))>2e6: kind='R'
        elif new is not None and original is not None and abs(float(new)-float(original))<=2e6 and (cur is None or abs(float(cur)-float(original))>2e6): kind='S'
        elif q==4: kind='Q4 파생'
        else: kind='X'
        if code not in fgcache: fgcache[code]=parse_code(code)[0]
        fv=fgcache[code].get((y,q,fs),{}).get(f)
        rec={**r,'classification':kind,'original_value':original,'fnguide_value':fv,'current_matches_fnguide':bool(cur is not None and fv is not None and close(float(cur),float(fv))),'new_matches_fnguide':bool(new is not None and fv is not None and close(float(new),float(fv))),'data_source':r.get('data_source','')}
        out.append(rec); counts[kind]+=1
    payload={'read_only':True,'db_writes':0,'summary':dict(counts),'rows':out,'sample_5_each':{k:[x for x in out if x['classification']==k][:5] for k in counts}}
    (OUT/'restated_2023plus_classified_20261028.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    with (OUT/'restated_2023plus_classified_20261028.csv').open('w',newline='') as f:
        cols=['id','stock_code','year','quarter','fs','field','classification','current_value','original_value','correction_value','fnguide_value','current_matches_fnguide','new_matches_fnguide','data_source']; w=csv.DictWriter(f,fieldnames=cols,extrasaction='ignore'); w.writeheader(); w.writerows(out)
    print(json.dumps({'summary':dict(counts),'rows':len(out),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
