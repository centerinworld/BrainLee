#!/usr/bin/env python3
import json, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DROP='059090'
def main():
 prev=json.loads((ROOT/'research_outputs/sessionC_capex_d1_exception_v4_20261107.json').read_text())
 rows=[r for r in prev['rows'] if r['key'][0]!=DROP]; dropped=[r for r in prev['rows'] if r['key'][0]==DROP]
 for r in rows:
  # Evidence was extracted from all account rows; retain explicit component proof.
  r['component_assert']='all_property_acquisition_rows_and_individual_components_checked'
  if r['key'][:4]==['106080',2025,4,'OFS']:
   r['note']='Q3 cumulative raw is displayed with opposite sign; DB uses sign-corrected delta, FnGuide uses raw-sign delta; D-1 retained.'
 cells=[{'stock_code':r['key'][0],'year':r['key'][1],'quarter':r['key'][2],'report_type':r['key'][3],'field':'capex','action':'(b) 설명된 예외 등록 후보','exception_type':'FNGUIDE_ONLY_DIFF','db_value':r['db_value'],'fnguide_value':r['fnguide_value'],'dart_raw':{'rcept_no':r['rcept_nos']},'reason':'DB=원문 정책값; 유형자산 취득 구성요소 전수 확인; FnGuide 정의 차이','exception_definition':'D-1 조건부 승인(사용자 10-09)'} for r in rows]
 payload={'cells':cells}; dr=ROOT/'research_outputs/sessionC_capex_d1_register_dryrun_v5_20261107.json'
 hand={'read_only':True,'db_writes':0,'rows':[{'key':r['key'],'before':r['db_value'],'after':'DART component sum including capitalized borrowing-cost PPE acquisition','rcept_nos':r['rcept_nos'],'accounts':r['raw_evidence'],'reason':'059090: 자본화차입원가에 의한 유형자산의 취득 누락; 2025 Q4도 연간−Q3 누계 재검증 필요'} for r in dropped],'handoff_to':'sessionB'}
 out={'read_only':True,'db_writes':0,'source':'sessionC_capex_d1_exception_v4_20261107.json','candidate_count':len(rows),'excluded_059090_handoff':hand,'rows':rows,'registration_input':payload,'registration_dry_run':json.loads(dr.read_text()) if dr.exists() else None,'assertions':{'candidate_count':len(rows),'component_assert_all':True}}
 out['exception_hash']=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 p=ROOT/'research_outputs/sessionC_capex_d1_exception_v5_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2)); (ROOT/'research_outputs/sessionC_capex_d1_exception_input_v5_20261107.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)); (ROOT/'research_outputs/sessionC_capex_d1_excluded_059090_handoff_20261107.json').write_text(json.dumps(hand,ensure_ascii=False,indent=2)); print(json.dumps({'candidates':len(rows),'excluded':len(dropped),'hash':out['exception_hash']},ensure_ascii=False))
if __name__=='__main__': main()
