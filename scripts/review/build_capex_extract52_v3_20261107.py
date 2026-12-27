#!/usr/bin/env python3
"""Read-only, source-file audit for the 52 CapEx extractor misses."""
import gzip,json,hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionB_capex_and112_reclass_20261107.json'
OUT=ROOT/'research_outputs/sessionA_capex_extract52_v3_20261107.json'
INCLUDE=('토지','건물','구축물','기계','차량','차량운반구','공구','공기구','비품','집기','시설장치','금형','건설중','기타유형','유형자산')
EXCLUDE=('무형','투자부동산','사용권','리스','금융','보증금','처분')
def load(p):
    p=Path(p)
    return json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None
def val(r):
    try:return abs(float(str(r.get('thstrm_amount')).replace(',','')))
    except (TypeError,ValueError):return None
def eligible(r):
    n=str(r.get('account_nm') or '').replace(' ','')
    return r.get('sj_div') in (None,'CF') and ('취득' in n or '증가' in n or '구입' in n) and any(x in n for x in INCLUDE) and not any(x in n for x in EXCLUDE) and val(r) is not None
def capex(raw):
    if raw is None:return None
    rs=[r for r in raw if eligible(r)]
    if not rs:return None
    std=[r for r in rs if 'PurchaseOfPropertyPlantAndEquipment' in str(r.get('account_id') or '')]
    chosen=std or rs
    return {'value':sum(val(r) for r in chosen),'rows':[{'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'amount':val(r)} for r in chosen]}
def tol(a,b,foreign=False):
    return a is not None and b is not None and abs(a-b)<=max(2_000_000,abs(b)*0.005 if foreign else 2_000_000)
def main():
    src=json.loads(SRC.read_text()); rows=[r for r in src['rows'] if r['classification']=='extractor_account_miss']; assert len(rows)==52
    matrix={tuple(r['key']):r for r in json.loads((ROOT/'research_outputs/sessionC_capex112_file_matrix_20261107.json').read_text())['rows']}
    missing=[]; measured=[]; reasons=Counter(); candidates=[]
    for x in rows:
        code,y,q,fs,field=x['key']; m=matrix[tuple(x['key'])]
        all_files={int(Path(z['path']).name.split('_')[1]):Path(z['path']) for z in m['files']}
        needed=[0] if q==0 else ([0,3] if q==4 else [q,q-1])
        files={n:all_files.get(n,ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{y}_{n}_{fs}.json.gz') for n in needed}
        absent=[str(p) for p in files.values() if not p.exists()]
        base={'key':x['key'],'row_ids':x.get('row_ids',[]),'db_value':x.get('db_value'),'fnguide_value':x.get('fnguide_value'),'naver_value':x.get('naver_value'),'required_files':{str(k):str(v) for k,v in files.items()},'db_writes':0}
        if absent:
            missing.append({**base,'classification':'raw_missing','missing_files':absent,'listing_note':'상장일·공시 부재 가능성은 원문 큐에서 별도 확인 필요'}); continue
        raws={n:load(p) for n,p in files.items()}; picks={n:capex(raws[n]) for n in raws}
        calc=None; formula=''
        if q==0: calc=picks[0]['value'] if picks[0] else None; formula='annual CF PP&E total or component sum'
        elif q==3: calc=(picks[3]['value']-picks[2]['value']) if picks[3] and picks[2] else None; formula='Q3 YTD - H1 YTD'
        elif q==4: calc=(picks[0]['value']-picks[3]['value']) if picks[0] and picks[3] else None; formula='annual - Q3 YTD (D-6)'
        if calc is None: reasons['eligible_row_missing_or_period_input_missing']+=1
        else: reasons['calculated']+=1
        db=x.get('db_value'); fg=x.get('fnguide_value'); cls='unresolved'
        if calc is not None and fg is not None and tol(calc,float(fg)) and (db is None or not tol(float(db),calc)):
            cls='candidate'
            if x.get('row_ids'): candidates.append({'row_id':x['row_ids'][0],'table':'financial_data','field':'capex_q' if field=='capex_q' else 'capex','op':'update','before':db,'after':calc,'source':'dart_raw','as_of':'2026-11-07','rcept_no':next((r.get('rcept_no') for p in picks.values() if p for r in p['rows'] if r.get('account_id')),None),'formula':formula})
        elif calc is not None and db is not None and tol(float(db),calc) and fg is not None and not tol(float(fg),calc): cls='exception_candidate'
        measured.append({**base,'classification':cls,'raw_rows_by_period':picks,'calculated_value':calc,'formula':formula,'db_value':db,'fnguide_value':fg,'naver_value':x.get('naver_value'),'reason':('계산값이 없어 필수 유형자산 취득 행 또는 직전 누계가 없음' if calc is None else '')})
    cand=json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); out={'read_only':True,'db_writes':0,'input_count':52,'missing_count':len(missing),'measured_count':len(measured),'missing':missing,'measured':measured,'classification_counts':dict(Counter(r['classification'] for r in missing+measured)),'missing_by_period':dict(Counter(str(r['key'][2]) for r in missing)),'reasons':dict(reasons),'candidates':candidates,'candidate_hash':hashlib.sha256(cand).hexdigest(),'dry_run':{'executed':False,'reason':'후보는 생성됐지만 적용 승인이 없어 실제 dry-run을 실행하지 않음'},'assertions':{'sum_52':len(missing)+len(measured)==52,'db_writes':0}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'missing':len(missing),'measured':len(measured),'candidates':len(candidates),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
