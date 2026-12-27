import json
import re
from fastapi import APIRouter
from db_compat import connect_primary_db

router=APIRouter()
def _json(v):
    if isinstance(v,str):
        try:return json.loads(v)
        except ValueError:return v
    return v
def _find(v,key):
    v=_json(v)
    if isinstance(v,dict):
        if key in v:return v[key]
        for x in v.values():
            y=_find(x,key)
            if y is not None:return y
    if isinstance(v,list):
        for x in v:
            y=_find(x,key)
            if y is not None:return y
    return None
def _missing(e):
    s=str(e).lower(); return 'does not exist' in s or 'no such table' in s
def _approval(conn,run_id):
    if not run_id:return None
    try: rows=conn.execute('select source,new_value_summary from data_fix_log where run_id=%s order by id desc limit 1',(run_id,)).fetchall()
    except Exception as e:
        if _missing(e):return None
        raise
    for row in rows:
        for v in row:
            if isinstance(v, str) and v.startswith(('agent_consensus_', 'user_approved_')):
                return v
            x=_find(v,'approval_ref')
            if x:return x
            m=re.search(r'approval_ref[=: ]+([A-Za-z0-9_.-]+)',str(v))
            if m:return m.group(1)
    return None
LABELS={
 'CF_QUARTERLY_MISMATCH':'현금흐름 분기 불일치','CFS_ANNUAL_NOT_FILED':'연결 연간 공시 없음',
 'DART_013_NO_FILING':'DART 공시 없음','DART_CIS_UNIT_ERROR':'DART 단위 오류','DEP_RAW_FRMTRM_ZERO':'감가상각 전기 원문 없음',
 'FNGUIDE_CF_RECLASS':'FnGuide 현금흐름 재분류 차이(원문 = DB)','FNGUIDE_FIRST_CFS_CUMULATIVE':'FnGuide 최초 연결 누계 기준 차이',
 'FNGUIDE_ONLY_DIFF':'FnGuide와 정의 차이(원문 = DB)','FNGUIDE_ONLY_DIFF_DERIVED':'FnGuide 파생값만 차이',
 'FNGUIDE_QUARTER_INCONSISTENT':'FnGuide 분기 정합성 불일치','FNGUIDE_SUBSTITUTED_CF_RECLASS':'FnGuide 현금흐름 대체 재분류',
 'FNGUIDE_SUBSTITUTED_DEFINITION':'FnGuide 정의 대체','FNGUIDE_SUBSTITUTED_FX_RATE':'FnGuide 환율 기준 대체',
 'FNGUIDE_SUBSTITUTED_NO_DART':'DART 원문 부재로 FnGuide 대체','FNGUIDE_SUBSTITUTED_PRE_LISTING':'상장 전 자료 대체',
 'FNGUIDE_TOTAL_BASIS':'FnGuide 합계 기준 차이(원문 = DB)','NO_CFS_QUARTERLY_RAW':'연결 분기 원문 없음',
 'NO_OFS_QUARTERLY_RAW':'별도 분기 원문 없음','NO_QUARTERLY_RAW':'분기 원문 없음','NO_RAW_TO_VERIFY_SIGN':'부호 검증 원문 없음',
 'NO_SAME_FS_ANNUAL':'같은 재무제표 연간 원문 없음','OFS_EQUITY_MISMATCH':'별도 자본 불일치','OFS_NO_EQUITY_FIELD':'별도 자본 필드 없음','OFS_NO_RAW':'별도 원문 없음',
 'RAW_BS_IDENTITY':'원문 재무상태표 항등식 불일치','RAW_C3_MISMATCH':'원문 3개월값 불일치','RAW_CIS_IS_DIVERGE':'원문 연결·별도 손익 차이','RAW_CONTRADICTION':'원문 상호 모순','RAW_NEGATIVE_DISCLOSED':'원문 음수 공시','RAW_UNIT_ERROR':'원문 단위 오류','RESTATED_UNIT_ERROR':'재작성 단위 오류',
 'UNVERIFIABLE_FX_BASIS':'환율 환산 방식 차이로 검증 불가','UNVERIFIABLE_DART_013':'DART 공시 없음','UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED':'원문 계정 미공시','UNVERIFIABLE_SOURCE_INCONSISTENT':'원문 자체 불일치(정정공시 없음)'}
@router.get('/api/cell-status/{code}')
def cell_status(code:str):
    c=connect_primary_db(readonly=True,timeout=30)
    try:
        out=[]
        try: ex=c.execute('select year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,approved_basis,run_id,created_at from financial_field_exception where stock_code=%s',(code,)).fetchall()
        except Exception as e:
            if _missing(e): ex=[]
            else: raise
        for r in ex:
            ev=_json(r[5]); out.append({'year':r[0],'quarter':r[1],'report_type':r[2],'field':r[3],'status':'exception','reason_code':r[4],'reason_label':LABELS.get(r[4],r[4]),'approved_basis':r[8],'approval_ref':_find(ev,'approval_ref') or _approval(c,r[9]),'run_id':r[9],'db_value':r[6],'fnguide_value':r[7],'created_at':r[10]})
        try: uv=c.execute('select year,quarter,report_type,field,reason_code,evidence,approved_basis,run_id,created_at from financial_field_unverifiable where stock_code=%s',(code,)).fetchall()
        except Exception as e:
            if _missing(e): uv=[]
            else: raise
        for r in uv:
            ev=_json(r[5]) or {}; out.append({'year':r[0],'quarter':r[1],'report_type':r[2],'field':r[3],'status':'unverifiable','reason_code':r[4],'reason_label':LABELS.get(r[4],r[4]),'approved_basis':r[6],'approval_ref':_find(ev,'approval_ref') or _approval(c,r[7]),'run_id':r[7],'db_value':_find(ev,'db_value'),'fnguide_value':_find(ev,'fnguide_value'),'policy_value':_find(ev,'policy_value'),'raw_amount':_find(ev,'raw_amount'),'currency':_find(ev,'currency'),'created_at':r[8]})
        return out
    finally: c.close()
