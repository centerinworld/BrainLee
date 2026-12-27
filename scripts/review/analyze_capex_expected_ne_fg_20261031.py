#!/usr/bin/env python3
import gzip,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fin_norm
INP=ROOT/'research_outputs/capex_classification_20261031.json'; OUT=ROOT/'research_outputs/capex_expected_ne_fg_causes_20261031.json'
def rows_for(code,y,q,fs):
    by,bq=fin_norm.dart_key_for_fiscal(code,y,q); p=fin_norm.RAW_DART/str(code)/f'{by}_{bq}_{fs}.json.gz'
    if not p.exists(): return []
    try: data=json.loads(gzip.decompress(p.read_bytes()))
    except Exception: return []
    return [r for r in data if any(k in str(r.get('account_nm') or '') for k in ('유형자산','무형자산','사용권','리스')) and '취득' in str(r.get('account_nm') or '')]
def main():
    src=json.loads(INP.read_text())['rows']; out=[]; stats=Counter()
    for x in src:
        if x['classification']!='기대값≠FG': continue
        accts=rows_for(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type']); vals=[]
        for r in accts: vals.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'thstrm_amount':r.get('thstrm_amount'),'thstrm_add_amount':r.get('thstrm_add_amount')})
        if not accts: cause='원문 계정 없음'
        elif x['compared_column']=='capex_q' and int(x['quarter']) in (1,2,3,4): cause='기간(누적·3개월) 또는 계정 조합'
        else: cause='DART·FnGuide 정의/정정공시 차이 미판정'
        stats[cause]+=1; out.append(dict(x,cause=cause,dart_capex_accounts=vals,account_ids=[r.get('account_id') for r in accts],fg_db_difference_rate=None if x['fnguide_value'] in (None,0) else (float(x['expected_value'] or 0)-float(x['fnguide_value']))/abs(float(x['fnguide_value']))))
    obj={'read_only':True,'db_writes':0,'source':str(INP),'rows':out,'summary':dict(stats),'note':'622칸에 DART 계정 증거를 붙였다. 기간·통화 정규화 후 조합 확정이 필요하다.'}; OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'rows':len(out),'causes':dict(stats),'output':str(OUT)},ensure_ascii=False))
if __name__=='__main__': main()
