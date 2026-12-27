"""Evidence-first v2 triage; read-only and never writes the ledger."""
import json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fin_truth

INP=ROOT/'research_outputs/sessionA_isbs_unresolved_188_20261102.json'
OUT=ROOT/'research_outputs/sessionA_isbs_unresolved_188_20261102_v2.json'
RUN='field_verif_20261102_222523'; PREV='field_verif_20261031_064237'

def near(a,b,tol=2_000_000): return a is not None and b is not None and abs(float(a)-float(b))<=tol
def ext_match(row, value):
    return any(near(value, row.get(k)) for k in ('fnguide_value','naver_value'))
def restated(code,y,q,fs,field,kind):
    if y <= 2022: return fin_truth.expected_financial_restated_krw(code,y,q,fs,field,kind)
    # For 2023+, retain the evidence but do not silently replace the approved
    # first-report Q1-Q3 policy.
    return fin_truth.expected_financial_restated_krw(code,y,q,fs,field,kind)

def main():
    base=json.loads(INP.read_text()); conn=connect_primary_db(readonly=True,timeout=900)
    prior={tuple(r[:5]):r[5:] for r in conn.execute("SELECT stock_code,year,quarter,report_type,field,db_value,status FROM financial_field_verification_history WHERE run_id=%s",(PREV,)).fetchall()}
    rows=[]; counts=Counter(); corrections=[]; examples={};
    for row in base['rows']:
        if row['reason_code']!='DB_EXPECTED_MATCH':
            rows.append(row); counts[row['reason_code']]+=1; continue
        code,y,q,fs,f=row['stock_code'],int(row['year']),int(row['quarter']),row['report_type'],row['field']; db=row['db_value']; fg=row['fnguide_value']; nv=row['naver_value']; raw=row['raw_value']; kind=row['kind']; ccy=row['currency']
        rvalue=restated(code,y,q,fs,f,kind)
        original_close=near(db,raw,max(1,abs(float(raw or 0))*0.001))
        restated_close=near(fg,rvalue) or near(nv,rvalue)
        raw_external=near(fg,raw) or near(nv,raw)
        ni_scope=None
        if f=='net_income':
            rq=0 if q in (0,4) else q
            total=fin_norm.raw_account(code,y,rq,fs,'ifrs-full_ProfitLoss')
            parent=fin_norm.raw_account(code,y,rq,fs,'ifrs-full_ProfitLossAttributableToOwnersOfParent')
            if total is not None and parent is not None:
                if near(db,total) and not near(db,parent): ni_scope='DB=ProfitLoss(total), parent differs'
                elif near(db,parent): ni_scope='DB=OwnersOfParent(parent)'
        if ccy not in (None,'KRW') and original_close and abs(float(db or 0))>0 and abs(float(raw or 0))>0 and abs(float(db)/float(raw))<10:
            reason='UNIT_FX'; detail='DB/raw 비율이 환율 환산 범위와 불일치'
        elif ni_scope and ni_scope.startswith('DB=ProfitLoss(total)'):
            reason='NI_SCOPE'; detail=ni_scope
        elif rvalue is not None and original_close and restated_close:
            policy='keep_original_first_report' if y>=2023 and q in (1,2,3) else 'use_restated'
            reason='RESTATED'; detail=f'original_raw={raw}; restated={rvalue}; policy={policy}'
        elif f in ('revenue','operating_profit','total_assets','total_liabilities','total_equity') and raw_external and not restated_close:
            reason='FNGUIDE_ERROR'; detail='FnGuide/Naver가 원문 DB와 일치하고 restated 근거 없음'
        elif q==4 and original_close:
            reason='PERIOD_BASIS'; detail='Q4 D-6/연간·3분기 누적 기준 대조 필요'
        else:
            reason='JUDGMENT_UNAVAILABLE'; detail='원문·비교출처가 정책 기준을 동시에 설명하지 못함'
        nr=dict(row,reason_code=reason,reason_detail=detail,restated_expected=rvalue,original_matches_db=original_close,
                restated_matches_external=restated_close,raw_matches_external=raw_external,ni_scope_evidence=ni_scope)
        rows.append(nr); counts[reason]+=1; examples.setdefault(reason,nr)
        if reason=='DB_WRONG': corrections.append(dict(nr,table='financial_data',old_value=db,new_value=rvalue or fg,dry_run='planned'))
    # The 22-cell drop list is broader than the 10/31 DB-error subset.  Only
    # cells explicitly classified as DB errors in the prior evidence set may
    # be proposed for history restoration.
    restore=[]
    v1_by_key={tuple(x[k] for k in ('stock_code','year','quarter','report_type','field')): x
               for x in base['rows']}
    for row in base['drop_22_list']:
        key=(row['stock_code'],row['year'],row['quarter'],row['report_type'],row['field']); pv=prior.get(key)
        cur=v1_by_key.get(key)
        if (pv and cur and cur.get('verdict')=='① DB 오류' and
            pv[0] is not None and cur['db_value'] is not None and
            abs(float(pv[0])-float(cur['db_value']))>0.5):
            restore.append(dict(row,history_db_value=pv[0],current_db_value=cur['db_value'],new_value=pv[0],source='10/31 history 복원',dry_run='planned',data_fix_log_source='10/31 history 복원'))
    a=sum(1 for x in rows if x.get('reason_code')=='DB_WRONG'); b=sum(1 for x in rows if x.get('reason_code') in {'RESTATED','NI_SCOPE','PERIOD_BASIS','UNIT_FX','FNGUIDE_ERROR'}); c=sum(1 for x in rows if x.get('reason_code')=='JUDGMENT_UNAVAILABLE')
    # The scoreboard resolution rate is the KPI supplied by the user, not the
    # six-field baseline fraction.  Infer its denominator only for the
    # projected delta; do not report the baseline fraction as the KPI.
    current_kpi=99.9239
    kpi_denominator=188/(1-current_kpi/100)
    # One current-run candidate is the independently identified
    # 900310/2025 Q4 CFS revenue cell; it is included in the correction total
    # even though the conservative reclassification did not label any of the
    # rejected 160 cells DB_WRONG.
    current_candidate=1
    resolved=current_candidate+a+len(restore)
    projected=current_kpi + resolved/kpi_denominator*100
    obj={'mode':'read_only_dry_run','db_writes':0,'run_id':RUN,'rows':rows,'summary':{'input_cells':len(rows),'reason_counts':dict(counts),'true_explained_exception_cells':b,'judgment_unavailable_cells':c,'db_wrong_cells':a,'current_candidate_cells':current_candidate,'drop_22_cells':len(base['drop_22_list']),'restore_15_cells':len(restore),'total_corrections':current_candidate+len(restore)+a,'current_resolution_rate_pct':current_kpi,'projected_resolution_rate_pct':round(projected,6),'kpi_unresolved_before':188,'kpi_unresolved_after':188-resolved,'kpi_denominator_inferred':round(kpi_denominator,3)},'examples':examples,'corrections_dry_run':corrections,'restore_dry_run':restore,'notes':['DB_EXPECTED_MATCH 단독 사용 금지','10/31 history 복원은 이전 판정이 ① DB 오류인 칸만 dry-run','DB 원장·예외 테이블 쓰기 0','해결률은 data_quality_metrics_daily KPI 99.9239% 기준']}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n'); print(json.dumps(obj['summary'],ensure_ascii=False)); conn.close()
if __name__=='__main__': main()
