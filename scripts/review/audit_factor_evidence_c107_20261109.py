"""C-107 supplement: split evidence basis for C-106 verdicts."""
from __future__ import annotations
import json, re
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
C106=ROOT/'research_outputs/sessionC_factor_after_fetch_20261109.json'
DOCS=ROOT/'research_outputs/session1_factor_event_docs_sample_20261109.json'
OUT=ROOT/'research_outputs/sessionC_factor_evidence_basis_20261109.json'

def excerpts(text):
    parts=[]
    for s in re.split(r'(?<=[.。])|\n+', text or ''):
        if any(k in s for k in ('주식병합','액면분할','감자비율','감자기준일','신주상장','감자전후 발행주식수','분할비율')):
            parts.append(s.strip())
    return parts[:12]

def main():
    c=json.loads(C106.read_text()); d=json.loads(DOCS.read_text())
    by={(x['stock_code'],x['event_date']):x for x in d['results']}
    old=[x for x in c['rows'] if x['classification']=='DB 맞음(가격 쪽 문제)']
    basis=[]
    for x in old:
        disclosure_confirmed=bool(x.get('raw_event_fields'))
        price_match=abs(float(x['observed_factor'])/float(x['db_factor'])-1)<=.05 if x.get('observed_factor') and x.get('db_factor') else False
        if disclosure_confirmed: b='① 공시 원문 비율과 DB factor 일치'
        elif price_match: b='③ 가격 관측비와만 일치'
        else: b='② 주식 수 이력과만 일치(공시 비율 미확인)'
        basis.append({'stock_code':x['stock_code'],'event_date':x['event_date'],'row_id':x['row_id'],'basis':b,'db_factor':x['db_factor'],'share_history_factor':x['share_history_factor'],'observed_factor':x['observed_factor'],'rcept_no':x.get('rcept_no'),'raw_path':x.get('raw_path')})
    unresolved=[]
    for x in c['rows']:
        if x['classification']!='판정 불가': continue
        y=by.get((x['stock_code'],x['event_date']),{})
        unresolved.append({'stock_code':x['stock_code'],'event_date':x['event_date'],'row_id':x['row_id'],'rcept_no':x.get('rcept_no'),'status':x['raw_status'],'raw_path':x.get('raw_path'),'excerpt_lines':excerpts(y.get('excerpt')),'why_unresolved':x['reason']})
    counts={k:sum(x['basis']==k for x in basis) for k in ('① 공시 원문 비율과 DB factor 일치','② 주식 수 이력과만 일치(공시 비율 미확인)','③ 가격 관측비와만 일치')}
    out={'read_only':True,'db_writes':0,'input':str(C106),'sample_size':len(c['rows']),'c106_db_match_basis_counts':counts,'c106_db_match_reclassified_as_unconfirmed':counts['② 주식 수 이력과만 일치(공시 비율 미확인)']+counts['③ 가격 관측비와만 일치'],'basis_rows':basis,'c106_unresolved_8_recheck':unresolved,'rules_for_164':['① 공시 원문에서 사건 유형·비율·효력일/변경상장일을 모두 확인한 경우만 공시 확인으로 분류','② 주식수 이력만 일치하면 공시 확인 아님; 원문 비율·일정 재검증 필요','③ 가격 관측비만 일치하면 가격 데이터·기준가·거래정지 검증 전에는 공시 확인 아님','복합 사건은 사건별 factor 곱과 권리락·증자 조정을 분리'], 'generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':counts,'unresolved_8':len(unresolved)},ensure_ascii=False))
if __name__=='__main__': main()
