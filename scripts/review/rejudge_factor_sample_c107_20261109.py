"""C-107: rejudge C-104 sample from session-1 saved documents only."""
from __future__ import annotations
import hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
DOCS=ROOT/'research_outputs/session1_factor_event_docs_sample_20261109.json'
FULL=ROOT/'research_outputs/session1_factor_event_docs_full_20261109.json'
PREV=ROOT/'research_outputs/sessionC_factor_after_1_86_20261109.json'
OUT=ROOT/'research_outputs/sessionC_factor_after_session1_docs_20261109.json'

def num(s):
    return float(s.replace(',',''))
def parse_excerpt(text):
    text=text or ''
    shares=[]
    for a,b in re.findall(r'(?:감자전|변경전|분할전|병합전)[^\d]{0,80}([\d,]+)[^\d]{0,80}(?:감자후|변경후|분할후|병합후)[^\d]{0,80}([\d,]+)',text):
        shares.append((num(a),num(b)))
    if not shares:
        pairs=re.findall(r'(\d{1,3}(?:,\d{3})+)\s+(\d{1,3}(?:,\d{3})+)',text)
        shares=[(num(a),num(b)) for a,b in pairs if num(a)>num(b)>0][:3]
    pct=re.findall(r'(?:감자비율|주식병합비율|분할비율)[^\d]{0,40}([\d.]+)\s*%',text)
    dates=re.findall(r'(20\d{2}년\s*\d{1,2}월\s*\d{1,2}일)',text)
    typ='감자' if '감자' in text else ('병합' if '병합' in text else ('분할' if '분할' in text else '미확인'))
    return {'event_type':typ,'share_pairs':shares[:3],'ratio_percent':[float(x) for x in pct[:5]],'dates':dates[:12]}

def main():
    prev=json.loads(PREV.read_text()); docs=json.loads(DOCS.read_text()); full=json.loads(FULL.read_text())
    by={(x['stock_code'],x['event_date']):x for x in docs['results']}
    rows=[]; candidates=[]
    for e in prev['events']:
        d=by.get((e['stock_code'],e['event_date']))
        excerpt=(d or {}).get('excerpt','')
        parsed=parse_excerpt(excerpt)
        factor=(parsed['share_pairs'][0][0]/parsed['share_pairs'][0][1]) if parsed['share_pairs'] else None
        r={'stock_code':e['stock_code'],'event_date':e['event_date'],'row_id':e['row_id'],'rcept_no':(d or {}).get('rcept_no') or e.get('rcept_no'),
           'status':(d or {}).get('status','NO_RESULT'),'raw_path':(d or {}).get('raw_path'),
           'excerpt':excerpt,'event_type':parsed['event_type'],'ratio_percent':parsed['ratio_percent'],
           'effective_standard_listing_dates':parsed['dates'],'disclosure_factor':factor,
           'db_factor':e.get('before'),'share_history_factor':e.get('after'),
           'observed_factor':e.get('price_window',{}).get('observed_post_over_pre'),
           'classification':'판정 불가','reason':'저장 원문에서 가격조정에 충분한 구조화 비율을 확인하지 못함'}
        if factor and r['db_factor']:
            db=float(r['db_factor']); obs=float(r['observed_factor'] or 0)
            if abs(db-factor)/factor<=.15:
                r['classification']='DB 맞음(가격 쪽 문제)'; r['reason']='공시 원문 주식수 비율과 저장 factor가 15% 이내'
            elif parsed['event_type'] in ('분할',) and '분할합병' in excerpt:
                r['classification']='가격 조정 부적절한 이벤트 유형'; r['reason']='분할합병은 단순 주식수 비율로 backward factor 확정 불가'
            elif obs and abs(obs-factor)/factor<=.15:
                r['classification']='DB 틀림'; r['reason']='공시 비율과 관측 가격비가 일치하고 저장 factor만 불일치'
                candidates.append({'table':'corporate_action_events','field':'backward_price_factor','row_id':e['row_id'],'before':e['before'],'after':factor,'source':'DART saved disclosure','as_of':'2026-11-09','rcept_no':r['rcept_no'],'krx_as_of':e['event_date']})
        rows.append(r)
    h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    counts={k:sum(r['classification']==k for r in rows) for k in ('DB 맞음(가격 쪽 문제)','DB 틀림','가격 조정 부적절한 이벤트 유형','판정 불가')}
    out={'read_only':True,'db_writes':0,'source_documents':str(DOCS),'full_document_index':str(FULL),'previous_rejudgement':str(PREV),'sample_size':len(rows),'counts':counts,'rows':rows,'apply_candidates':candidates,'candidate_hash':h,'unresolved_rcepts_count':len(full.get('unresolved_rcepts',[])),'unresolved_rcepts':full.get('unresolved_rcepts',[]),'sample_fetch_no_data_or_error':[{'stock_code':r['stock_code'],'event_date':r['event_date'],'rcept_no':r.get('rcept_no'),'status':r['status']} for r in docs['results'] if r['status']!='SAVED'],'null_rcept_rows_in_sample':[{'stock_code':e['stock_code'],'event_date':e['event_date'],'reason':'rcept_no 없음'} for e in rows if not e.get('rcept_no')], 'rules_for_164':['감자·병합: 원문 old/new 주식수와 효력·변경상장일 확인 후 factor=old/new','분할·분할합병: 단일 주식수 비율로 확정하지 않고 복합사건 hold','유상증자·권리락: 별도 이론가 규칙','관측비는 지수·거래정지·기준가를 확인한 뒤 보조 증거로 사용'], 'generated_at':datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':counts,'candidates':len(candidates)},ensure_ascii=False))
if __name__=='__main__': main()
