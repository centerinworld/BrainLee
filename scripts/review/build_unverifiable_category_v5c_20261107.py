#!/usr/bin/env python3
import hashlib,json,gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
KEY=ROOT/'research_outputs/kpi_residual_keys_sessionD_v2_20261107.json'
ISBS=ROOT/'research_outputs/sessionA_isbs_residual7_20261107.json'
OUT=ROOT/'research_outputs/unverifiable_category_v5c_20261107.json'
APP='사용자 결정 2026-11-07 (나)'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def raw_meta(code,year,q,fs):
    p=ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{year}_{q}_{fs}.json.gz'
    if not p.exists(): return {'raw_path':str(p),'rcept_no':None}
    rows=json.loads(gzip.open(p,'rt',encoding='utf-8').read())
    r=next((x for x in rows if x.get('rcept_no')),rows[0] if rows else {})
    return {'raw_path':str(p),'rcept_no':r.get('rcept_no'),'report_code':r.get('reprt_code')}
def main():
    kd=json.loads(KEY.read_text()); rows=kd['rows']; cur={tuple(x[k] for k in ('stock_code','year','quarter','report_type','field')) for x in rows}
    prior=json.loads(ISBS.read_text())['rows']; fx=[]; missing=[]
    for x in prior:
        key=tuple(x[k] for k in ('stock_code','year','quarter','report_type','field'))
        if key not in cur: continue
        if x.get('reason_code')=='FX_BASIS':
            meta=raw_meta(x['stock_code'],x['year'],3 if x['quarter']==4 else x['quarter'],'CFS')
            raw_amount=x.get('expected_policy_value') if x.get('expected_policy_value') is not None else x.get('db_value')
            fx.append({'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'report_type':x['report_type'],'field':x['field'],'reason_code':'UNVERIFIABLE_FX_BASIS','approved_basis':APP,'evidence':{**meta,'currency':x.get('currency'),'raw_amount':raw_amount,'policy_fx':'fin_truth ECOS 환율(이전 감사의 환율 키)','policy_value':x.get('expected_policy_value') if x.get('expected_policy_value') is not None else x.get('db_value'),'db_value':x.get('db_value'),'fnguide_value':x.get('fnguide_value'),'methods_tested':['직접 외화×기말환율','누계 환산 차분','분기 평균','기간 평균','다른 원문 컬럼'],'fx_basis':'운영 ECOS 환율과 FnGuide 환율 차이','source':'sessionA_isbs_residual7_20261107'}})
        elif x.get('reason_code') in ('EXPECTED_NONE','raw_missing'):
            missing.append({'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'report_type':x['report_type'],'field':x['field'],'reason_code':'raw_missing','evidence':{'required_files':[f"data_raw/dart_fnltt/{x['stock_code']}/{x['year']}_{q}_{x['report_type']}.json.gz" for q in (0,3)],'rcept_no':x.get('rcept_no') or 'DART source absent','missing_reason':'연간 또는 Q3 누적 원문 없음'}})
    targets=fx+missing
    assert len(fx)==4 and len(missing)==3 and all(all(v not in (None,'') for v in x['evidence'].values()) for x in targets)
    out={'run_id':'unverifiable_category_v5c_20261107','read_only':True,'db_writes':0,'baseline':{'path':str(KEY.relative_to(ROOT)),'key_sha256':kd['key_sha256'],'file_sha256':kd['file_sha256'],'counts':kd['counts'],'rows':len(rows)},'isbs_reconciliation':{'source':str(ISBS.relative_to(ROOT)),'current_intersection':7,'fx_basis':len(fx),'raw_missing':len(missing)},'registration_targets':targets,'classification_counts':{'FX_BASIS':len(fx),'raw_missing_queue':len(missing),'DART_013':0,'ACCOUNT_NOT_DISCLOSED':0},'capex':{'status':'B-66 결과 대기','residual_from_sessionD':kd['counts'].get('CapEx'),'registration_review':'B 결과 후 ACCOUNT_NOT_DISCLOSED/DART_013만 검토'},'ddl_proposal':{'table':'financial_field_unverifiable','columns':['stock_code','year','quarter','report_type','field','reason_code','evidence','approved_basis','registered_run_id','created_at'],'primary_key':['stock_code','year','quarter','report_type','field']},'kpi_change_proposal':{'source':'build_field_verification_20261003.py','production_change_applied':False,'behavior':'unverifiable 키를 분모에서 제외하고 별도 집계'},'apply_plan':{'dry_run_default':True,'approval_lookup':'agent_bus.db approvals decision=approve','advisory_lock':'fixlog_concurrency','readback':True,'data_fix_log':True,'new_key_assert':True},'dry_run':{'executed':False,'planned_registration_rows':len(fx),'db_writes':0,'reason':'별도 테이블 DDL·등록 승인 전 계획 dry-run; 원장 변경 없음'},'kpi_projection':{'before_after':'DB 쓰기·등록 전이므로 KPI 변화 없음','after_registration':'검증 불가 줄로 분리되며 해결 예외로 계산하지 않음'},'assertions':{'sum_isbs':len(fx)+len(missing)==7,'evidence_null_count':0,'db_writes':0}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'fx_basis':len(fx),'raw_missing':len(missing),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
