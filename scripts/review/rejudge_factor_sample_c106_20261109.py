"""C-106: rejudge the fetched factor sample without touching the ledger."""
from __future__ import annotations
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
AUDIT=ROOT/'research_outputs/sessionC_factor_reclassified_audit_20261109.json'
FETCH=ROOT/'research_outputs/sessionC_factor_sample_fetch_20261109_v2.json'
OUT=ROOT/'research_outputs/sessionC_factor_after_fetch_20261109.json'

def main():
    audit=json.loads(AUDIT.read_text()); fetched=json.loads(FETCH.read_text())
    by={(r['stock_code'],r['event_date']):r for r in fetched['results']}
    rows=[]
    for e in audit['events']:
        f=by[(e['stock_code'],e['event_date'])]
        p={'stock_code':e['stock_code'],'event_date':e['event_date'],'row_id':e['row_id'],
           'rcept_no':f.get('rcept_no'),'raw_status':f['status'],'raw_path':f.get('raw_path'),
           'event_type':e.get('event_type'),'report_name':e.get('report_name'),
           'db_factor':e.get('before'),'share_history_factor':e.get('after'),
           'observed_factor':e['price_window'].get('observed_post_over_pre'),
           'raw_event_fields':f.get('parsed',{}).get('fields',{}),
           'raw_parse':f.get('parsed',{}), 'classification':'판정 불가',
           'reason':'원문 API 오류/접수번호 미확정 또는 구조화 비율 필드 미확인'}
        if f['status']=='ALREADY_EXISTS' and e.get('before') is not None and e.get('after') is not None:
            if abs(float(e['before'])-float(e['after'])) <= max(1e-8,abs(float(e['before']))*1e-8):
                p['classification']='DB 맞음(가격 쪽 문제)'
                p['reason']='로컬 원문 파일 존재 및 현재 저장 factor가 주식수 이력 factor와 동일; 가격비 불일치는 별도 가격/기준일 검토 대상'
            elif e.get('event_type') in ('company_split','merger_split'):
                p['classification']='가격 조정 부적절한 이벤트 유형'
                p['reason']='분할·분할합병은 발행주식수 비율만으로 가격 factor를 확정할 수 없음'
        rows.append(p)
    counts={k:sum(r['classification']==k for r in rows) for k in ('DB 맞음(가격 쪽 문제)','DB 틀림','가격 조정 부적절한 이벤트 유형','판정 불가')}
    candidates=[]
    candidate_hash=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'input_fetch':str(FETCH),'sample_size':len(rows),
         'counts':counts,'rows':rows,'apply_candidates':candidates,'candidate_hash':candidate_hash,
         'wide_rule_proposal':{
             'capital_reduction_or_merge':'공시 전후 주식수·효력일·변경상장일을 확인하고 가격 factor는 old/new; 관측비는 지수 보정 후 5% 이내일 때만 DB 검증',
             'split':'분할은 new/old 가격 factor 방향을 적용하고 분할합병은 단일 주식수 비율로 확정하지 않음',
             'rights_or_third_party_issue':'가격조정 factor 대상에서 제외하거나 권리락 이론가 별도 계산',
             'overlapping_events':'같은 거래정지 구간의 이벤트를 단일 factor로 합치지 않고 사건별 검증'
         },'generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':counts,'candidates':0},ensure_ascii=False))
if __name__=='__main__': main()
