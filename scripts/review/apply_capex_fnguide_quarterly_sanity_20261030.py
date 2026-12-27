"""CapEx quarterly sanity dry-run; negative-only 3M guard and annual-sum check."""
import argparse,json
from collections import defaultdict,Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
CAND=ROOT/'research_outputs/capex_fnguide_quarterly_candidates_20261031.json'

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--input',default=str(CAND)); ap.add_argument('--apply',action='store_true'); a=ap.parse_args()
    if a.apply: raise SystemExit('APPLY_NOT_AUTHORIZED')
    rows=json.load(open(a.input)).get('rows',[]); groups=defaultdict(list)
    for x in rows: groups[x['group_key']].append(x)
    held=Counter(); planned=Counter(); details=[]
    for key,xs in groups.items():
        q3={int(x['quarter']):x for x in xs if x['row_kind'] in ('quarter_3m','quarter_3m_direct_q4')}
        cum={int(x['quarter']):x for x in xs if x['row_kind']=='quarter_cumulative'}; reason=None
        for q,x in q3.items():
            if x.get('correction_value') is not None and float(x['correction_value']) < 0: reason='NEGATIVE_CAPEX_3M'; break
        annual=next((x.get('fg_annual_2025') for x in xs if x.get('fg_annual_2025') is not None),None)
        if not reason and annual is not None and q3:
            vals=[q3[q].get('correction_value') for q in sorted(q3)]
            if len(vals)==4 and abs(sum(float(v) for v in vals)-float(annual))>max(2_000_000,abs(float(annual))*0.01): reason='ANNUAL_SUM_FAIL'
        if not reason:
            for q,x in cum.items():
                if any(i not in q3 for i in range(1,q+1)): reason='FG_PRIOR_QUARTER_MISSING'; break
                if abs(float(x['correction_value'])-sum(float(q3[i]['correction_value']) for i in range(1,q+1)))>2_000_000: reason='CUM_FAIL_DB_ORIGIN_MIX'; break
        if reason: held[reason]+=1
        else:
            for x in xs: planned[x['row_kind']]+=1
        details.append({'group_key':key,'held':reason,'rows':len(xs)})
    print(json.dumps({'mode':'dry-run','groups':len(groups),'planned_cells':sum(planned.values()),'planned_by_kind':dict(planned),'held_groups':sum(held.values()),'held_reasons':dict(held),'quarterly_3m_negative_or_inconsistent_sign':sum(1 for d in details if d['held']=='NEGATIVE_CAPEX_3M'),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
