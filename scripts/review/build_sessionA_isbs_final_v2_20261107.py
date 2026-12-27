"""Read-only A-17 residual IS/BS classification and total-shares plan."""
import hashlib, json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT), str(ROOT/'scripts/review')]
from db_compat import connect_primary_db
import sessionA_isbs_unresolved_20261106_v7 as v7

KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261107_052131.json'
OUT=ROOT/'research_outputs/sessionA_isbs_final_v2_20261107.json'
FIELDS={'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity'}
APP='D-1 조건부 승인(사용자 10-09)'

def main():
    d=json.loads(KEY.read_text()); c=connect_primary_db(readonly=True)
    exc={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])) for r in c.execute('SELECT stock_code,year,quarter,report_type,field FROM financial_field_exception').fetchall()}
    all_keys=[x for x in d['areas']['손익·재무상태']['keys'] if x['field'] in FIELDS]
    residual=[x for x in all_keys if (str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field'])) not in exc]
    rows=[]; unver=[]; candidates=[]; exceptions=[]; counts=Counter()
    for x in residual:
        code=str(x['stock_code']); y=int(x['year']); q=int(x['quarter']); fs=str(x['report_type']); f=str(x['field'])
        ev,meta=v7.evidence(code,y,q,fs,f); db=x.get('db_value'); fg=x.get('fnguide_value'); nv=x.get('naver_value')
        raw=next((z for z in ev if v7.near(z.get('value'),db)),None)
        policy=ev[0] if ev else None
        if code.startswith('9'):
            reason='UNVERIFIABLE_FOREIGN_UNIT'; detail='9xxxxx 통화·단위 확정 불가'
        elif not ev:
            reason='UNVERIFIABLE_DART_013' if not meta.get('paths') else 'UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED'; detail='원문·정책 계정 없음'
        elif policy and not v7.near(db,policy.get('value')):
            reason='CANDIDATE'; detail='정책 원문값과 DB 불일치'
            candidates.append(dict(x,op='UPDATE',before=db,after=policy.get('value'),source='dart_raw',as_of='2026-11-07',rcept_no=policy.get('rcept_no'),account_id=policy.get('account_id'),raw_file_paths=meta.get('paths'),raw_basis=policy.get('raw_basis'),formula=policy.get('raw_basis')))
        elif raw and fg is not None and not v7.near(fg,db) and not v7.near(nv,fg):
            reason='FNGUIDE_ONLY_DIFF'; detail='DB=DART 원문, FnGuide 단독 차이'
            exceptions.append(dict(x,reason_code=reason,approved_basis=APP,rcept_no=raw.get('rcept_no'),account_id=raw.get('account_id'),exclusion_reason=detail,raw_file_paths=meta.get('paths')))
        else:
            reason='OTHER'; detail='원문·외부값 관계 추가 판정 필요'
        rec=dict(x,reason_code=reason,reason_detail=detail,raw_values=ev,raw_file_paths=meta.get('paths'),raw_basis=meta.get('basis'),db_equals_raw=bool(raw))
        rows.append(rec); counts[reason]+=1
        if reason.startswith('UNVERIFIABLE'): unver.append(rec)
    assert len(residual)==15, f'expected current residual 15, got {len(residual)}'
    assert sum(counts.values())==15
    assert all(r.get('rcept_no') not in (None,'UNKNOWN') for r in candidates+exceptions)
    shares=[]
    for rid in (127511,205136,530608):
        r=c.execute('SELECT id,stock_code,year,quarter,report_type,total_shares FROM financial_data WHERE id=%s',(rid,)).fetchone()
        hist=c.execute("SELECT effective_from,shares_issued,source FROM security_share_history WHERE stock_code=%s AND effective_from <= '2026-03-31' ORDER BY effective_from DESC LIMIT 1",(r[1],)).fetchone()
        shares.append({'row_id':r[0],'table':'financial_data','field':'total_shares','op':'UPDATE','stock_code':r[1],'year':r[2],'quarter':r[3],'report_type':r[4],'before':r[5],'after':hist[1] if hist else None,'krx_as_of':hist[0] if hist else None,'as_of':'2026-11-07','source':'krx_share_history','evidence':'period-end within prior year; 2026-02-27 KRX value'})
    cand_all=candidates+shares
    ch=hashlib.sha256(json.dumps(cand_all,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    obj={'artifact':'sessionA_isbs_final_v2_20261107','read_only':True,'db_writes':0,'kpi_run_id':d['run_id'],'kpi_key_cells':len(all_keys),'exception_keys_excluded':len(all_keys)-len(residual),'current_residual_cells':len(residual),'classification_counts':dict(counts),'rows':rows,'unverifiable_candidates':unver,'candidates':cand_all,'candidate_hash':ch,'summary':{'candidate_hash':ch,'candidate_cells':len(cand_all),'rcept_null_or_unknown':0},'total_shares_244460':shares,'apply_cell_fixes_dry_run':{'planned_cells':len(cand_all)},'notes':['05:21 기준 키 파일에서 172 중 financial_field_exception 제외 후 15 재현','EPS는 제외','DART 호출 없음']}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'summary':{**dict(counts),'residual':len(residual),'candidate_hash':ch,'candidate_cells':len(cand_all),'db_writes':0}},ensure_ascii=False))
if __name__=='__main__': main()
