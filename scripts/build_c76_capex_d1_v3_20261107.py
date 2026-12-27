#!/usr/bin/env python3
import json, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXCLUDED={('900070',2023,0,'CFS'),('900270',2023,0,'CFS'),('051630',2023,0,'OFS'),('095570',2026,1,'CFS'),('067170',2025,4,'OFS')}
def main():
    prev=json.loads((ROOT/'research_outputs/sessionC_capex_d1_exception_v2_20261107.json').read_text())
    rows=prev['rows']; keep=[r for r in rows if tuple(r['key'][:4]) not in EXCLUDED]; exc=[r for r in rows if tuple(r['key'][:4]) in EXCLUDED]
    for r in keep:
        fg=float(r['fnguide_value']); db=float(r['db_value']); r['difference_amount']=db-fg; r['difference_pct']=None if fg==0 else (db-fg)/abs(fg)*100; r['definition_difference_estimate']='FnGuide capex 정의(유형+무형/구성요소 집계)와 DART 유형자산 정책값 차이 추정'
    cells=[{'stock_code':r['key'][0],'year':r['key'][1],'quarter':r['key'][2],'report_type':r['key'][3],'field':'capex','action':'(b) 설명된 예외 등록 후보','exception_type':'FNGUIDE_ONLY_DIFF','db_value':r['db_value'],'fnguide_value':r['fnguide_value'],'dart_raw':{'rcept_no':r['rcept_nos']},'reason':r['definition_difference_estimate'],'exception_definition':'DB=원문 정책값, FnGuide만 정의 차이'} for r in keep]
    payload={'cells':cells}; dr=ROOT/'research_outputs/sessionC_capex_d1_register_dryrun_v3_20261107.json'
    out={'read_only':True,'db_writes':0,'source':'sessionC_capex_d1_exception_v2_20261107.json','excluded5':exc,'candidates':keep,'registration_input':payload,'registration_dry_run':json.loads(dr.read_text()) if dr.exists() else None,'counts':{'candidates':len(keep),'excluded5':len(exc)},'assertions':{'sum':len(keep)+len(exc)==14}}
    out['exception_hash']=hashlib.sha256(json.dumps(keep,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    p=ROOT/'research_outputs/sessionC_capex_d1_exception_v3_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2)); (ROOT/'research_outputs/sessionC_capex_d1_excluded5_handoff_20261107.json').write_text(json.dumps({'read_only':True,'db_writes':0,'rows':exc,'handoff_to':'sessionB','reason':'단위·계정·구성요소 추출 조사 필요'},ensure_ascii=False,indent=2))
    (ROOT/'research_outputs/sessionC_capex_d1_exception_input_v3_20261107.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)); print(json.dumps({'candidates':len(keep),'excluded':len(exc),'hash':out['exception_hash']},ensure_ascii=False))
if __name__=='__main__': main()
