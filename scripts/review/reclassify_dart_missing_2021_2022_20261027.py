#!/usr/bin/env python3
"""Reclassify the 2021~22 DART missing manifest before any further fetch."""
from __future__ import annotations
import json, random, sys
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'scripts/review')]
from db_compat import connect_primary_db  # noqa: E402
import fin_norm  # noqa: E402
import dart_keys  # noqa: E402
from api_rate_limiter import api_limiter  # noqa: E402
import fetch_dart_cashflow_20261002 as fd  # noqa: E402

BASE=ROOT/'research_outputs/dart_missing_2021_2022_20261027'
SRC=BASE/'manifest.json'; STATE=BASE/'state.json'; OUT=BASE/'reclassified.json'

def main():
    rows=json.loads(SRC.read_text())['rows']
    state=json.loads(STATE.read_text()) if STATE.exists() else {'done':{}}
    conn=connect_primary_db(timeout=120,readonly=True)
    try:
        sector={str(r[0]): str(r[1] or '')+' '+str(r[2] or '')+' '+str(r[3] or '') for r in conn.execute("SELECT stock_code,sector_large,sector_mid,sector_small FROM stock_universe")}
        out=[]
        for r in rows:
            code,y,q,fs=r['stock_code'],int(r['year']),int(r['quarter']),r['fs']
            eff=fin_norm.effective_fs(code,y,fs)
            by,bq=fin_norm.dart_key_for_fiscal(code,y,q)
            eff_path=fin_norm.RAW_DART/code/f'{by}_{bq}_{eff}.json.gz'
            financial='금융' in sector.get(code,'') or any(x in sector.get(code,'') for x in ('보험','은행','증권','금융투자'))
            prior=state.get('done',{}).get(f'{code}:{y}:{q}:{fs}')
            if r['lifecycle']!='CANDIDATE': category=r['lifecycle']
            elif financial: category='FINANCIAL_SECTOR'
            elif eff != fs and eff_path.exists(): category='LOCAL_EXISTS_OTHER_FS'
            else: category='TRUE_FETCH_CANDIDATE'
            out.append({**r,'effective_fs':eff,'effective_raw_path':str(eff_path),'effective_raw_exists':eff_path.exists(),'financial_sector':financial,'prior_status':prior,'category':category})
    finally: conn.close()
    candidates=[r for r in out if r['category']=='TRUE_FETCH_CANDIDATE' and not r['effective_raw_exists']]
    sample=random.Random(20261027).sample(candidates,min(20,len(candidates)))
    test=[]; keys=dart_keys.ordered_keys(); corp=json.load(open(ROOT/'data_cache/dart_corp_codes.json'))
    for r in sample:
        rec={k:r[k] for k in ('stock_code','year','quarter','fs','effective_fs')}; rec['api_calls']=0
        corp_code=corp.get(r['stock_code']); got=None; st=None
        if not corp_code: st='NO_CORP_CODE'
        else:
            for key in keys:
                if not dart_keys.allow(key): continue
                from dart_key_manager import backfill_quota_key
                api_limiter.wait('DART', quota_key=backfill_quota_key(rec['api_calls']), caller='reclassify_dart_missing'); rec['api_calls']+=1
                got,st=fd.fetch(key,corp_code,r['year'],r['quarter'],r['effective_fs'])
                if got is not None: break
        rec.update(status='DATA' if got else ('NO_DATA_013' if st=='013' else 'ERROR'), rows=len(got or []), dart_status=st)
        test.append(rec)
    result={'generated_at':datetime.now().astimezone().isoformat(),'db_writes':0,'source':str(SRC),'state_before':{'processed':len(state.get('done',{})),'counts':state.get('counts',{})},'population':len(out),'counts':dict(Counter(r['category'] for r in out)),'effective_fs_changes':sum(r['effective_fs']!=r['fs'] for r in out),'rows':out,'sample_size':len(test),'sample':test,'sample_data_rate':sum(r['status']=='DATA' for r in test)/len(test) if test else 0,'decision':'REVIEW_REQUIRED: resume full fetch only if sample_data_rate > 0.5'}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'output':str(OUT),'counts':result['counts'],'effective_fs_changes':result['effective_fs_changes'],'sample_size':len(test),'sample_data':sum(r['status']=='DATA' for r in test),'sample_013':sum(r['status']=='NO_DATA_013' for r in test),'sample_errors':sum(r['status']=='ERROR' for r in test),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
