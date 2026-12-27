#!/usr/bin/env python3
import json, hashlib, gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DROP=('072770',2026,1,'CFS')
def load(path):
 d=json.loads(gzip.open(path,'rt',encoding='utf-8').read()); rows=d if isinstance(d,list) else d.get('list',d.get('data',[]));
 return rows
def main():
 prev=json.loads((ROOT/'research_outputs/sessionC_capex_d1_exception_v3_20261107.json').read_text())
 rows=[r for r in prev['candidates'] if tuple(r['key'][:4])!=DROP]
 dropped=[r for r in prev['candidates'] if tuple(r['key'][:4])==DROP]
 for r in rows:
  comps=[]
  for e in r['raw_evidence']:
   for a in e['accounts']:
    if any(w in (a.get('account_nm') or '') for w in ('유형자산','시설장치','비품','차량','공구','건설중')): comps.append(a)
  r['ppe_components']=comps; r['component_assert']=bool(comps)
 assert all(r['component_assert'] for r in rows)
 hand={'read_only':True,'db_writes':0,'rows':[{'key':d['key'],'before':d['db_value'],'after':13437272,'rcept_no':'20260515001065','accounts':[{'account_nm':'시설장치의 취득','amount':'10700000'},{'account_nm':'비품의 취득','amount':'2737272'}],'reason':'DB omitted 비품; DART component sum'} for d in dropped],'handoff_to':'sessionB'}
 cells=[{'stock_code':r['key'][0],'year':r['key'][1],'quarter':r['key'][2],'report_type':r['key'][3],'field':'capex','action':'(b) 설명된 예외 등록 후보','exception_type':'FNGUIDE_ONLY_DIFF','db_value':r['db_value'],'fnguide_value':r['fnguide_value'],'dart_raw':{'rcept_no':r['rcept_nos']},'reason':'DB=원문 정책값; FnGuide 정의 차이; 구성요소 전수 확인','exception_definition':'D-1 조건부 승인(사용자 10-09)'} for r in rows]
 payload={'cells':cells}; dr=ROOT/'research_outputs/sessionC_capex_d1_register_dryrun_v4_20261107.json'
 out={'read_only':True,'db_writes':0,'source':'sessionC_capex_d1_exception_v3_20261107.json','candidate_count':len(rows),'excluded_072770':hand,'rows':rows,'registration_input':payload,'registration_dry_run':json.loads(dr.read_text()) if dr.exists() else None,'assertions':{'candidate_count':len(rows),'component_assert_all':True}}
 out['exception_hash']=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 p=ROOT/'research_outputs/sessionC_capex_d1_exception_v4_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2)); (ROOT/'research_outputs/sessionC_capex_d1_exception_input_v4_20261107.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)); (ROOT/'research_outputs/sessionC_capex_d1_excluded_072770_handoff_20261107.json').write_text(json.dumps(hand,ensure_ascii=False,indent=2)); print(json.dumps({'candidates':len(rows),'hash':out['exception_hash']},ensure_ascii=False))
if __name__=='__main__': main()
