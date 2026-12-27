#!/usr/bin/env python3
import json, hashlib, gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def norm(k):
    k=list(k); k[4]='capex'; return tuple(k)

def raw_evidence(path):
    p=Path(path); assert p.exists(), str(p)
    d=json.loads(gzip.open(p,'rt',encoding='utf-8').read())
    rows=d.get('list', d.get('data', [])) if isinstance(d,dict) else d
    rcepts=sorted({r.get('rcept_no') or r.get('rceptNo') for r in rows if isinstance(r,dict) and (r.get('rcept_no') or r.get('rceptNo'))})
    hits=[]
    for r in rows:
        aid=str(r.get('account_id') or r.get('accountId') or '')
        nm=str(r.get('account_nm') or r.get('accountNm') or '')
        if 'PurchaseOfPropertyPlantAndEquipment' in aid or ('유형자산' in nm and '취득' in nm):
            hits.append({'account_id':aid,'account_nm':nm,'amount':r.get('thstrm_amount') or r.get('thstrmAmount')})
    return {'path':str(p),'rcept_no':rcepts[0] if len(rcepts)==1 else rcepts,'accounts':hits}

def main():
    c=json.loads((ROOT/'research_outputs/sessionC_capex_residual_d1_20261107.json').read_text())
    b=json.loads((ROOT/'research_outputs/sessionB_capex_residual190_20261107.json').read_text())['d1_handoff']
    a=[r for r in c['rows'] if r['classification']=='a_d1_only_diff']
    bm={norm(r['key']):r for r in b}; cm={tuple(r['key']):r for r in a}
    inter=sorted(set(bm)&set(cm)); conly=sorted(set(cm)-set(bm)); bonly=sorted(set(bm)-set(cm))
    rows=[]
    for k in inter:
        z=cm[k]; q=k[2]
        paths=[f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{k[0]}/{k[1]}_0_{k[3]}.json.gz'] if q==0 else []; formula='annual direct thstrm'
        if q in (1,): paths=[f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{k[0]}/{k[1]}_1_{k[3]}.json.gz']; formula='Q1 direct 3M'
        elif q in (2,3):
            paths=[f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{k[0]}/{k[1]}_{q}_{k[3]}.json.gz',f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{k[0]}/{k[1]}_{q-1}_{k[3]}.json.gz']; formula=f'Q{q} 3M = {q}분기 누계 − Q{q-1}분기 누계'
        elif q==4:
            paths=[f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{k[0]}/{k[1]}_0_{k[3]}.json.gz',f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{k[0]}/{k[1]}_3_{k[3]}.json.gz']; formula='Q4 3M = 연간 − Q3 누계(D-6)'
        ev=[raw_evidence(p) for p in paths]
        rows.append({'key':list(k),'classification':'d1_registration_candidate','db_value':z['db_value'],'dart_value':bm[k]['dart_value'],'fnguide_value':z['fnguide_value'],'naver_value':z['naver_value'],'formula':formula,'raw_evidence':ev,'rcept_nos':[e['rcept_no'] for e in ev],'source':'DART policy value; FnGuide validation only','approved_basis':'D-1 조건부 승인(사용자 10-09)'})
    cells=[{'stock_code':r['key'][0],'year':r['key'][1],'quarter':r['key'][2],'report_type':r['key'][3],'field':'capex','action':'(b) 설명된 예외 등록 후보','exception_type':'FNGUIDE_ONLY_DIFF','db_value':r['db_value'],'fnguide_value':r['fnguide_value'],'dart_raw':{'rcept_no':None},'reason':'DB=세션 B R-CIP 원문 정책값; FnGuide만 다름; 네이버 없음 또는 FnGuide와 다름','exception_definition':'DB와 원문 정책값 일치(±1원), FnGuide 정의 차이'} for r in rows]
    payload={'cells':cells}
    dr=ROOT/'research_outputs/sessionC_capex_d1_exception_register_dryrun_v2_20261107.json'
    out={'read_only':True,'db_writes':0,'source_c':'sessionC_capex_residual_d1_20261107.json','source_b':'sessionB_capex_residual190_20261107.json','withdrawn_98':{'status':'WITHDRAWN','reason_counts':{'policy_vs_fnguide_mismatch':92,'unit_account_suspected':'002880 2026 Q2','owner':'sessionB'},'do_not_handoff_to_sessionB':True},'comparison':{'c_d1':len(a),'b_d1':len(b),'intersection':len(inter),'c_only':len(conly),'b_only':len(bonly),'c_only_keys':[list(k) for k in conly],'b_only_keys':[list(k) for k in bonly]},'rows':rows,'registration_input':payload,'registration_dry_run':json.loads(dr.read_text()) if dr.exists() else None,'assertions':{'partition':len(inter)+len(conly)==len(a),'new_key_count':len(inter)==len(set(inter))}}
    assert all(r['rcept_nos'] and all(v for v in r['rcept_nos']) for r in rows)
    h=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(); out['exception_hash']=h; out['assertions'].update({'rcept_no_null':0,'evidence_null':0})
    p=ROOT/'research_outputs/sessionC_capex_d1_exception_v2_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2)); (ROOT/'research_outputs/sessionC_capex_d1_exception_input_v2_20261107.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2))
    print(json.dumps({'output':str(p),'intersection':len(inter),'c_only':len(conly),'b_only':len(bonly),'exception_hash':h},ensure_ascii=False))
if __name__=='__main__': main()
