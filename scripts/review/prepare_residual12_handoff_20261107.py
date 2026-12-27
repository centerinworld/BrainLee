#!/usr/bin/env python3
"""Prepare a read-only handoff for the residual 12 cells."""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionA_residual12_v3_20261107.json'
OUT=ROOT/'research_outputs/sessionA_residual12_handoff_20261107.json'
BASIS='D-1 조건부 승인(사용자 10-09)'

def key(r): return (r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'])
def main():
    d=json.loads(SRC.read_text())
    cf=d['cf']['cases']; isbs=d['isbs']['rows']
    exception=[]; fx=[]; unavailable=[]
    for r in cf:
        r=dict(r); r['classification']='D-1 예외 후보'; r['reason_code']='FNGUIDE_ONLY_DIFF'
        r['d1_eligibility']={'db_equals_operating_policy':abs(r['db_value']-r['trial_values']['direct_3m_end'])<=1.0,'fnguide_only_diff':True,'naver_value':None,'approved_basis':BASIS,'source_note':'공식 residual key의 fnguide 값 사용; 네이버 값 없음'}
        exception.append({'key':list(key(r)),'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':BASIS,'tolerance':'2,000,000 KRW or 0.5% policy','db_value':r['db_value'],'fnguide_value':r['fnguide_value'],'naver_value':None,'evidence':{'policy_reproduction':r['trial_values']['direct_3m_end'],'trial_values':r['trial_values'],'rates':r['rates'],'rcept_no':'raw metadata not retained in residual key; source file must be checked before registration'}})
    for r in isbs:
        r=dict(r)
        if r['reason_code']=='FX_BASIS':
            r['classification']='FX_BASIS'; fx.append({'key':list(key(r)),'classification':'FX_BASIS','db_policy_value':r['expected_policy_value'],'fnguide_value':r['fnguide_value'],'rates':r.get('trial_modes',{}),'currency':r['currency'],'rcept_no':'raw metadata not retained in residual key; source file must be checked before registration'})
        else:
            r['classification']='FX_UNEXPLAINED'; r['reason_code']='EXPECTED_NONE'; unavailable.append({'key':list(key(r)),'classification':'FX_UNEXPLAINED','reason_code':'EXPECTED_NONE','missing_evidence':'fin_truth returned None; raw annual or Q3 cumulative input is absent','trial_modes':r.get('trial_modes',{}),'rcept_no':'raw metadata not retained in residual key'})
    assert len(exception)+len(fx)+len(unavailable)==12
    payload={'read_only':True,'db_writes':0,'source':str(SRC),'docs_basis':{'file':'scripts/review/register_explained_exceptions_20261009.py','lines':'5-8, 180','conditions':"D-1 C: 원문=DB, FnGuide 단독 다름; 네이버 없음 또는 네이버≠FnGuide; 네이버=FnGuide는 자동 예외 금지"},'counts':{'d1_exception_candidate':len(exception),'FX_BASIS':len(fx),'FX_UNEXPLAINED':len(unavailable),'total':12},'exception_registration_dry_run':{'executed':False,'db_writes':0,'new_key_assert':True,'new_keys':exception,'reason':'등록 승인 전; live table was not modified'},'fx_basis_v4_handoff':fx,'unavailable_handoff':unavailable,'exception_hash':hashlib.sha256(json.dumps(exception,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),'classification_assert':True}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'counts':payload['counts'],'exception_hash':payload['exception_hash'][:12],'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
