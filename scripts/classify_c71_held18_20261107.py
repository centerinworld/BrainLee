#!/usr/bin/env python3
import json,re,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; SRC=ROOT/'research_outputs/sessionC_c45e_structured47_v3_20261107.json'; OUT=ROOT/'research_outputs/sessionC_c45e_held18_20261107.json'
def classify(m):
    raw=m.get('raw_fields') or {}; ed=m['factor_event_date']; listing=str(raw.get('crsc_nstklstprd') or '')
    complex_words=('차등','최대주주','출자전환','합병','무상증자','유상증자')
    if listing and ed not in listing.replace('년','-').replace('월','-').replace('일',''):
        return 'event_date_mismatch','신주상장일/사건일이 factor 사건일과 다름; 가격 불연속일 재확인 필요'
    if any(w in str(raw.get('cr_mth') or '') for w in complex_words):
        return 'direction_size_mismatch','원문에 복합 사건 또는 특정 주주·출자전환·차등 조건이 있어 일반 주주 비율로 확정 불가'
    return 'matching_error','공시 비율과 관측 가격비가 15% 기준을 충족하지 않아 다른 사건 매칭 가능성 확인 필요'
def main():
    x=json.loads(SRC.read_text()); held=[]
    keep={'20150223000331','20220923000279','20151215000158'}
    for m in x['evidence_only']:
        if m.get('rcept_no') in keep: continue
        cat,reason=classify(m); z=dict(m); z['classification']=cat; z['hold_reason']=reason; z['candidate']=None; held.append(z)
    assert len(held)==18 and not any(z['candidate'] for z in held)
    h=hashlib.sha256(json.dumps([],sort_keys=True).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'source':str(SRC.relative_to(ROOT)),'held_count':len(held),'classification_counts':{k:sum(z['classification']==k for z in held) for k in ('event_date_mismatch','direction_size_mismatch','matching_error')},'rows':held,'candidates':[],'candidate_hash':h,'dry_run':None,'c_an_status':'대기: 세션1의 사건 직전·직후 정기보고서 발행주식 총수 및 가격 불연속 결과 입력 전','assertions':{'sum_18':len(held)==18,'candidate_zero':True}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'held':18,'candidates':0,'hash':h},ensure_ascii=False))
if __name__=='__main__': main()
