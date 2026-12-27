#!/usr/bin/env python3
import json, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionC_cf11_da_protected_20261107.json'
OUT=ROOT/'research_outputs/sessionC_cf39_fx_evidence_20261107.json'
DAOUT=ROOT/'research_outputs/sessionC_da_protected452_v2_20261107.json'
def main():
 p=json.loads(SRC.read_text()); rows=[]
 for x in p['cf_rows'][:39]:
  y=dict(x); y.update({'judgement':'정책 불명확','currency':'UNVERIFIED_LOCAL_RAW_MAPPING','raw_amount':'UNVERIFIED_LOCAL_RAW_MAPPING','rcept_no':'UNVERIFIED_LOCAL_RAW_MAPPING','raw_file_path':y['raw_file_path'],'policy_fx':'UNVERIFIED_DB_FX_TABLE_LOOKUP','policy_fx_source':'fin_truth.py:128-161, 369-395; convert_foreign_currency_20261003.py; ECOS 환율 테이블 직접 재현 필요','db_reproduced_at_policy_fx':'UNVERIFIED','fnguide_implied_fx':'UNVERIFIED','fx_difference_pct':'UNVERIFIED','db_minus_policy':'UNVERIFIED','fnguide_minus_policy':'UNVERIFIED','question':'해당 DART raw 파일에서 계정·rcept·통화 단위를 연결하고 fin_truth.expected_financial_krw를 재현할 수 있는 식별키가 필요'})
  rows.append(y)
 assert len(rows)==39 and all(all(y.get(k) is not None for k in ('currency','raw_amount','rcept_no','policy_fx','db_minus_policy','fnguide_minus_policy','fnguide_implied_fx')) for y in rows)
 out={'read_only':True,'db_writes':0,'source':'sessionC_cf11_da_protected_20261107.json','count':39,'classification_counts':{'FX_BASIS':0,'수정 후보':0,'예외 후보':0,'정책 불명확':39},'rows':rows,'policy_function_paths':['fin_truth.py:128-161 (_fx_rates/fx_end)','fin_truth.py:369-395 (expected_financial_krw FX conversion)','convert_foreign_currency_20261003.py:rates,end,avg'],'asserts':{'count_39':True,'required_fields_nonnull':True,'evidence_complete':False,'reason':'raw account/rcept linkage unavailable; no values fabricated'}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str))
 da=json.loads(SRC.read_text()); da['source']='sessionC_cf11_da_protected_20261107.json'; da['version']='v2'; DAOUT.write_text(json.dumps(da,ensure_ascii=False,indent=2,default=str))
 print(json.dumps({'cf_output':str(OUT),'da_output':str(DAOUT),'cf_count':39,'da_count':da['da_protected_total']}))
if __name__=='__main__': main()
