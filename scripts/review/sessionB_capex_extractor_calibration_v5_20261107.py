"""B-27e: read-only CapEx calibration with explicit DART outflow sign normalization."""
from __future__ import annotations
import json, random, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_extractor_calibration_20261106 import harness_dart, close

OUT=ROOT/'research_outputs/sessionB_capex_extractor_calibration_v5_20261107.json'

def normalize_capex(value):
    """Store PP&E cash outflows as positive magnitudes, matching ledger/FG."""
    if value in (None, ''): return None
    return abs(float(str(value).replace(',','')))

def one(rows):
    n=len(rows); m=sum(bool(x['match_normalized']) for x in rows)
    return {'n':n,'match':m,'rate_pct':round(100*m/n,4) if n else 0}

def summary(rows):
    return {'overall':one(rows),
            'year':{str(y):one([x for x in rows if x['year']==y]) for y in sorted({x['year'] for x in rows})},
            'quarter':{str(q):one([x for x in rows if x['quarter']==q]) for q in sorted({x['quarter'] for x in rows})},
            'fs':{fs:one([x for x in rows if x['fs']==fs]) for fs in ('CFS','OFS')}}

def main():
    c=connect_primary_db(readonly=True, timeout=900)
    gold=[dict(x) for x in c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value from financial_field_verification where field='capex' and status='확정(2소스)'")]
    c.close(); random.Random(20261107).shuffle(gold)
    rows=[]
    for x in gold:
        d=harness_dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']))
        raw=d.get('value'); norm=normalize_capex(raw)
        rows.append({'stock_code':str(x['stock_code']),'year':int(x['year']),'quarter':int(x['quarter']),'fs':str(x['report_type']),
                     'db':x.get('db_value'),'fg':x.get('fnguide_value'),'raw':raw,'normalized':norm,
                     'match_before':close(raw,x.get('db_value')) and close(raw,x.get('fnguide_value')),
                     'match_normalized':close(norm,x.get('db_value')) and close(norm,x.get('fnguide_value')),
                     'missing':norm is None,'sources':d.get('sources',[]),'missing_reason':d.get('missing_reason')})
    available=[x for x in rows if not x['missing']]
    half=len(available)//2; train=available[:half]; valid=available[half:]
    # Use the normalized value to classify the remaining mismatches.
    def typ(x):
        if x['missing']: return x.get('missing_reason') or 'raw_value_missing'
        if x['match_before'] and not x['match_normalized']: return 'raw_sign_convention'
        if x['match_normalized']: return 'resolved_by_sign_normalization'
        q=x['quarter']
        if q==4:return 'q4_or_period_rule'
        if x['fs']=='OFS':return 'ofs_mapping_or_scope'
        return 'other_value_mismatch'
    for x in rows:x['type_after_normalization']=typ(x)
    mismatches=[x for x in valid if not x['match_normalized']]
    top=Counter(x['type_after_normalization'] for x in mismatches)
    samples={k:[x for x in mismatches if x['type_after_normalization']==k][:5] for k,_ in top.most_common(3)}
    before=summary(available)
    def before_metric(z):
        n=len(z); m=sum(bool(x['match_before']) for x in z)
        return {'n':n,'match':m,'rate_pct':round(100*m/n,4) if n else 0}
    before_split={'train':before_metric(train),'validation':before_metric(valid)}
    after={'train':summary(train),'validation':summary(valid),'gap_pct':round(summary(train)['overall']['rate_pct']-summary(valid)['overall']['rate_pct'],4)}
    out={'run_id':'B27e-capex-calibration-v5-20261107','read_only':True,'db_writes':0,'seed':20261107,
         'normalization_rule':'normalize before any cumulative difference: CapEx cash outflow abs(raw); no DB writes',
         'gold_count':len(gold),'raw_available':len(available),'raw_missing':len(rows)-len(available),
         'sign_distribution_before':{'db':dict(Counter('positive' if (x.get('db_value') or 0)>0 else 'negative' if (x.get('db_value') or 0)<0 else 'zero' for x in gold)),
                                     'fnguide':dict(Counter('positive' if (x.get('fnguide_value') or 0)>0 else 'negative' if (x.get('fnguide_value') or 0)<0 else 'zero' for x in gold)),
                                     'raw_by_year_fs':{}},
         'baseline':before,'baseline_split':before_split,'normalized':after,'remaining_type_counts':dict(top),'remaining_type_samples':samples,
         'validation_mismatch_samples':mismatches[:15]}
    raw_counts=Counter()
    for x in rows:
        v=x.get('raw')
        if v is None: continue
        key=f"{x['year']}|{x['fs']}"; raw_counts[key + '|positive' if float(v)>0 else key+'|negative' if float(v)<0 else key+'|zero']+=1
    out['sign_distribution_before']['raw_by_year_fs']=dict(raw_counts)
    def sign(v): return 'positive' if v is not None and float(v)>0 else 'negative' if v is not None and float(v)<0 else 'zero'
    out['sign_distribution_by_year']={'db':dict(Counter(f"{x['year']}|{sign(x.get('db_value'))}" for x in gold)),
                                     'fnguide':dict(Counter(f"{x['year']}|{sign(x.get('fnguide_value'))}" for x in gold))}
    out['before_after_overall']={'before':before['overall'],'after_validation':after['validation']['overall']}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'gold':len(gold),'available':len(available),'before_validation':before['overall']['rate_pct'],'after_validation':after['validation']['overall']['rate_pct'],'remaining':dict(top)},ensure_ascii=False))
if __name__=='__main__': main()
