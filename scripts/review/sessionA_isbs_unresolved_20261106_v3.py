"""Read-only v3 triage for the current KPI IS/BS unresolved population."""
import json, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fin_truth

KEYS=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
V2=ROOT/'research_outputs/sessionA_isbs_unresolved_188_20261102_v2.json'
OUT=ROOT/'research_outputs/sessionA_isbs_v3_20261106.json'
FIELDS={'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity'}

def near(a,b,tol=2_000_000):
    return a is not None and b is not None and abs(float(a)-float(b))<=tol

def expected(code,y,q,fs,f,kind):
    if y>=2023:
        return fin_truth.expected_financial_fnguide_basis(code,y,q,fs,f,kind)
    return fin_truth.expected_financial_restated_krw(code,y,q,fs,f,kind)

def kind(q, annual, f):
    return fin_truth.financial_column_kind({'quarter':q,'is_annual':annual}, f)

def main():
    keydoc=json.loads(KEYS.read_text()); current=keydoc['areas']['손익·재무상태']['keys']
    old=json.loads(V2.read_text()); oldmap={(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']):x for x in old['rows']}
    conn=connect_primary_db(readonly=True,timeout=900)
    # Evidence for changes since the 188-cell snapshot.  This is read-only;
    # data_fix_log is used only as an audit lookup.
    oldkeys=set(oldmap); newkeys={(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']) for x in current}
    changed=[]
    for key in sorted(oldkeys-newkeys):
        q=oldmap[key]
        logs=conn.execute("SELECT table_name,old_value_summary,new_value_summary,source,run_id,fixed_at FROM data_fix_log WHERE scope LIKE %s AND source IS NOT NULL ORDER BY fixed_at DESC LIMIT 20",(f"%{q['stock_code']}%{q['year']}%",)).fetchall()
        changed.append({'key':list(key),'kind':'dropped','v2_status':q.get('current_status'),'v2_verdict':q.get('verdict'),'data_fix_log_matches':[list(r) for r in logs]})
    rows=[]; counts=Counter(); examples={}; missing_raw=[]
    for x in current:
        code=str(x['stock_code']); y=int(x['year']); q=int(x['quarter']); fs=x['report_type']; f=x['field']; annual=(q==0)
        k=kind(q,annual,f)
        raw=fin_norm.raw(code,y,q,fs,f)
        exp=expected(code,y,q,fs,f,k)
        db=x.get('db_value'); fg=x.get('fnguide_value'); nv=x.get('naver_value')
        ext_raw=near(fg,raw) or near(nv,raw)
        ext_exp=near(fg,exp) or near(nv,exp)
        if exp is None:
            reason='expected_none'; detail='fin_truth 기대값 None'
        elif raw is None:
            reason='still_unavailable'; detail='DART 원문 파일 또는 계정 매칭 없음'; missing_raw.append(x)
        elif near(db,raw):
            reason='db_matches_dart'; detail='DB가 DART 원문과 일치; 외부값과의 정책 차이는 별도 근거 없음'
        elif ext_raw:
            reason='candidate'; detail='DB≠DART, FnGuide/Naver가 DART와 일치'
        elif fg is None and nv is None:
            reason='candidate_dart_only'; detail='DART 값은 있으나 외부 대조값 없음'
        elif q==4:
            reason='period_basis'; detail='Q4 D-6=연간−Q3 누적 기준 추가 대조 필요'
        else:
            reason='still_unavailable'; detail='원문·외부값·정책 기준이 함께 일치하지 않음'
        rec=dict(x,kind=k,raw_value=raw,expected_value=exp,external_matches_raw=ext_raw,external_matches_expected=ext_exp,reason_code=reason,reason_detail=detail,raw_source='fin_norm.raw' if raw is not None else None)
        rows.append(rec); counts[reason]+=1; examples.setdefault(reason,rec)
    # Candidate dry-run only; no SQL write or data_fix_log insert.
    candidates=[dict(r,op='UPDATE',before=r.get('db_value'),after=r.get('raw_value'),source='DART raw; v3 dry-run',data_fix_log_dry_run=True) for r in rows if r['reason_code']=='candidate']
    exceptions=[dict(r,approved_basis=r['reason_code'],tolerance_krw=2_000_000,register_dry_run=True) for r in rows if r['reason_code'] in {'db_matches_dart','period_basis','expected_none'}]
    obj={'mode':'read_only_dry_run','db_writes':0,'source_key_file':str(KEYS.relative_to(ROOT)),'source_run_id':keydoc['run_id'],'input_cells':len(rows),'rows':rows,'dropped_from_v2':changed,'new_since_v2':[], 'missing_raw_for_collection':missing_raw,'candidates_dry_run':candidates,'exceptions_dry_run':exceptions,'summary':{'counts':dict(counts),'assert_sum':sum(counts.values()),'candidate_cells':len(candidates),'candidate_dart_only_cells':counts['candidate_dart_only'],'exception_registration_cells':len(exceptions),'judgment_unavailable_cells':counts['still_unavailable']+counts['candidate_dart_only'],'v2_input_cells':188,'current_kpi_cells':len(rows),'user_stated_kpi_cells':173,'kpi_count_discrepancy':len(rows)-173},'examples':examples,'notes':['원장 쓰기 0','원문 미수집은 DART 저장소 수집 대상만 산출; FnGuide 호출 없음','최신 KPI 키 파일과 kpi_snapshot이 177칸을 보고하므로 173칸과의 차이는 별도 기록']}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
    print(json.dumps(obj['summary'],ensure_ascii=False)); conn.close()
if __name__=='__main__': main()
