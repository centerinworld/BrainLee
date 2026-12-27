#!/usr/bin/env python3
from __future__ import annotations
import gzip, hashlib, json, sys
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.apply_cell_fixes import candidate_hash, validate_row

BASELINE=ROOT/'research_outputs/kpi_claude_check_20261113_postapply14_baseline_dryrun.json'
RAW_ROOT=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
TOL=2_000_000.0; MAX_PART=400; AS_OF='2026-11-14'

def num(v):
    if v in (None,'','-','—'): return None
    try: return float(str(v).replace(',',''))
    except (TypeError,ValueError): return None
def path(code,y,q,fs): return RAW_ROOT/str(code)/f'{y}_{q}_{fs}.json.gz'
def raw(p):
    if not p.exists(): return None
    with gzip.open(p,'rt',encoding='utf-8') as f: x=json.load(f)
    return x if isinstance(x,list) else None
def norm(x): return str(x or '').replace(' ','').replace('\u00a0','')
def accounts(rows,field):
    names=('감가상각비','유형자산감가상각비') if field=='depreciation' else ('감가상각비및무형자산상각비','유무형자산감가상각비','유형자산및무형자산상각')
    out=[]
    for r in rows:
        if r.get('sj_div') not in (None,'CF') and '현금흐름' not in norm(r.get('sj_nm')): continue
        if norm(r.get('account_nm')) in names: out.append(r)
    return out if len(out)==1 else []
def value(p,field):
    rows=raw(p)
    if rows is None: return None,'raw_file_missing',[]
    hit=accounts(rows,field)
    if not hit: return None,'no_single_standalone_account',[]
    r=hit[0]; v=num(r.get('thstrm_amount'))
    if v is None: return None,'raw_amount_missing',hit
    if str(r.get('currency') or '')!='KRW': return None,'non_KRW_currency',hit
    return v,None,hit

def main():
    inp=json.loads(BASELINE.read_text()); targets=[]
    for r in inp['rows']:
        code,y,q,fs,field,db,fg,status=r[0],r[1],r[2],r[3],r[15],r[5],r[6],r[8]
        if field in ('depreciation','depreciation_amortization') and status in ('미확인(DB 없음)','원인 조사'):
            targets.append({'stock_code':str(code),'year':int(y),'quarter':int(q),'report_type':str(fs),'field':field,'db_value':db,'fnguide_value':fg})
    # The supplied design says 6,684, but the authoritative baseline rows
    # currently contain a different unresolved D&A population.  Do not trim
    # it to fit the requested denominator; preserve the discrepancy.
    c=connect_primary_db(readonly=True,timeout=900); cand=[]; reasons=Counter(); detail=Counter()
    try:
        for t in targets:
            code,y,q,fs,field=t['stock_code'],t['year'],t['quarter'],t['report_type'],t['field']; table='cash_flow_data' if field=='depreciation' else 'financial_data'
            row=c.execute(f"SELECT id,{field},is_annual,report_type FROM {table} WHERE stock_code=%s AND year=%s AND quarter=%s AND ((%s=0 AND is_annual=true) OR (%s<>0 AND is_annual=false)) AND report_type=%s ORDER BY CASE WHEN report_type='CFS' THEN 0 ELSE 1 END, CASE WHEN quarter=0 THEN 0 ELSE 1 END, id DESC LIMIT 1",(code,y,q,q,q,fs)).fetchone()
            if not row: reasons['ledger_row_missing']+=1; continue
            rid,before,isannual,selected=row
            if before is not None: reasons['db_not_NULL']+=1; continue
            if str(selected)!=fs: reasons['report_type_mismatch']+=1; continue
            m=c.execute("SELECT config_value FROM stock_collection_config WHERE stock_code=%s AND config_key='fs_quirk:fiscal_month'",(code,)).fetchone()
            if not m or str(m[0])!='12': reasons['non_December_or_month_unknown']+=1; continue
            p=path(code,y,q,fs); cur,why,hits=value(p,field)
            if why: reasons[why]+=1; continue
            formula='Q1_direct'; used=[(q,cur,hits)]; paths=[str(p)]
            if q in (2,3):
                pp=path(code,y,q-1,fs); prev,w2,h2=value(pp,field)
                if w2: reasons[f'prior_for_Q{q}:{w2}']+=1; continue
                cur-=prev; formula=f'Q{q}_YTD_minus_Q{q-1}_YTD'; used.append((q-1,prev,h2)); paths.append(str(pp))
            elif q==4:
                ap=path(code,y,0,fs); qp=path(code,y,3,fs); annual,wa,ha=value(ap,field); q3,w3,h3=value(qp,field)
                if wa or w3: reasons[f'Q4_dependency:{wa or w3}']+=1; continue
                cur=annual-q3; formula='annual_Q0_minus_Q3_YTD'; used=[(0,annual,ha),(3,q3,h3)]; paths=[str(ap),str(qp)]
            fg=num(t['fnguide_value'])
            if fg is None: reasons['fnguide_missing']+=1; continue
            if abs(cur-fg)>TOL: reasons['fnguide_outside_2m']+=1; continue
            ev={'dart_paths':paths,'account_rows':[[{k:x.get(k) for k in ('account_id','account_nm','thstrm_amount','rcept_no','currency','reprt_code')} for x in hs] for _,_,hs in used],'formula':formula,'currency':'KRW','fiscal_month':12,'fnguide_value':fg,'fnguide_difference':cur-fg,'fnguide_status':'within_2m'}
            r={'table':table,'op':'UPDATE','row_id':int(rid),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'before':None,'after':cur,'source':'dart_raw_single_standalone_account','as_of':AS_OF,'rcept_no':next((x.get('rcept_no') for _,_,hs in used for x in hs if x.get('rcept_no')),None),'evidence':ev}
            validate_row(r); cand.append(r); reasons['candidate']+=1; detail[(field,q)]+=1
    finally: c.close()
    h=candidate_hash(cand); outs=[]
    for i in range(0,len(cand),MAX_PART):
        p=ROOT/'research_outputs'/f'sessionAuto_rd_candidates_part{i//MAX_PART+1}_20261114.json'
        if p.exists(): raise RuntimeError(f'refuse_overwrite:{p}')
        p.write_text(json.dumps({'candidates':cand[i:i+MAX_PART],'summary':{'candidate_hash':h}},ensure_ascii=False,indent=2)+'\n'); outs.append(str(p))
    s=ROOT/'research_outputs/sessionAuto_rd_summary_20261114.md'
    if s.exists(): raise RuntimeError(f'refuse_overwrite:{s}')
    lines=['# RD D&A 안전 일괄 후보 생성 요약 (2026-11-14)','', '- DB 쓰기: 0 (SELECT/read-only 연결만 사용)',f'- 대상: {len(targets):,}칸; 후보: {len(cand):,}칸; candidate_hash: `{h}`','- 입력: KPI baseline rows, SHA-256: `'+hashlib.sha256(BASELINE.read_bytes()).hexdigest()+'`','- 설계 문서의 6,684칸과 baseline의 실제 unresolved D&A 행 수가 달라 부분집합 맞추기를 하지 않고 baseline 전체를 보존했다.','', '## 조건별 개수','', '| 구분 | 건수 |','|---|---:|']+[f'| {k} | {v:,} |' for k,v in sorted(reasons.items())]+['','## 후보 산식','', '| field/quarter | 건수 |','|---|---:|']+[f'| {a}/{b} | {v:,} |' for (a,b),v in sorted(detail.items())]+['','## 정책 결정이 필요한 칸','',f'- {len(targets)-len(cand):,}칸: 단독계정·원문·기간·통화·12월·FnGuide 대조 조건을 충족하지 못한 잔여','', '## 검증','', '- 후보마다 DART 절대경로·rcept_no·계정 행·산식·통화·FnGuide 값/차이를 evidence에 기록했다.','- `apply_cell_fixes.validate_row()`와 `candidate_hash()`를 실제 호출했다.','- 적용/DB 쓰기/커밋/서비스 재시작은 하지 않았다.','- 기존 산출물 덮어쓰기는 거부한다.']
    s.write_text('\n'.join(lines)+'\n'); outs.append(str(s))
    print(json.dumps({'targets':len(targets),'candidates':len(cand),'candidate_hash':h,'reasons':dict(reasons),'outputs':outs,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
