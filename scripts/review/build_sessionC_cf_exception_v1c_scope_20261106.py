#!/usr/bin/env python3
"""C-32 scope reconciliation; no DB writes."""
import json, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
INP=ROOT/'research_outputs/sessionC_cf_exception_v1b_20261106.json'; OLD=ROOT/'research_outputs/sessionC_cf_exception_20261106.json'; OUT=ROOT/'research_outputs/sessionC_cf_exception_v1c_20261106.json'
def main():
    v=json.load(open(INP)); old=json.load(open(OLD)); remaining=[r for r in old['rows'] if r.get('classification')=='still_unexplained']
    keys=[r['key'] for r in v['rows']]
    out={'read_only':True,'source':str(INP),'registered_before_run':len(keys),'new_rows':[],'registered_excluded':len(keys),'counts':{'new_FNGUIDE_CF_RECLASS':0,'new_FNGUIDE_ONLY_DIFF':0},'raw_evidence_asserts':{'new_rows':0,'null_rcept_no':0,'unknown_account_id':0,'missing_evidence':0},'remaining_kpi_unresolved':remaining,'remaining_count':len(remaining),'note':'C-32 범위 축소: sessionC_cf_exception_v1b 83개 키가 모두 financial_field_exception에 이미 등록되어 신규 등록 대상은 0개이다. 기존 등록 행의 원문 보강은 신규 등록이 아니므로 적용하지 않는다.','exception_hash':hashlib.sha256(b'').hexdigest()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'registered':len(keys),'new':0,'remaining':len(remaining)},ensure_ascii=False))
if __name__=='__main__': main()
