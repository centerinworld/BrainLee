"""Fail-closed v4 evidence pass; never writes the ledger or calls FnGuide."""
import json, sys, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

INP=ROOT/'research_outputs/sessionA_isbs_v3_20261106.json'
OUT=ROOT/'research_outputs/sessionA_isbs_v4_20261106.json'
QUEUE=ROOT/'research_outputs/dart_fetch_queue_isbs_20261107.json'
RAW_ROOT=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')

def main():
    v3=json.loads(INP.read_text()); conn=connect_primary_db(readonly=True)
    rows=[]; queue=[]
    for r in v3['rows']:
        code=str(r['stock_code']); y=int(r['year']); q=int(r['quarter']); fs=r['report_type']
        # The authoritative raw tree is absent in this runtime.  Therefore no
        # DB_EXPECTED_MATCH is promoted to an exception merely from fin_norm.
        raw_path=str(RAW_ROOT/code/f"{y}_{q}_{fs}.json.gz")
        rr=dict(r, raw_file_path=raw_path, raw_file_exists=Path(raw_path).exists(),
                raw_rcept_no=None, raw_report_code=None, raw_account_id=None,
                raw_account_nm=None, raw_value=None, db_equals_raw=False)
        if not rr['raw_file_exists']:
            if r['reason_code']=='expected_none':
                rr['reason_code']='expected_none'; rr['reason_detail']='fin_truth 기대값 None; 원문 파일도 없음'
            else:
                rr['reason_code']='UNEXPLAINED'; rr['reason_detail']='DART 원문 파일 없음; 독립 원문 대조 불가'
            queue.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':r['field'],'dart_key':None,'raw_path':raw_path,'reason':'RAW_MISSING','api_calls_required':1})
        else:
            # No file parser is allowed to fall back to fin_norm here.
            rr['reason_code']='UNEXPLAINED'; rr['reason_detail']='원문 파서 미실행; 독립 대조 전 보류'
        rows.append(rr)
    # Exact, mutually exclusive counts.
    from collections import Counter
    counts=Counter(r['reason_code'] for r in rows)
    # Exception registration is deliberately empty until a raw rcept/account
    # comparison proves one of the requested explanation codes.
    obj={'mode':'read_only_dry_run','db_writes':0,'fnguide_calls':0,'dart_calls':0,
         'source':str(INP.relative_to(ROOT)),'rows':rows,'summary':{'input_cells':len(rows),'counts':dict(counts),'assert_sum':sum(counts.values()),'exception_registration_cells':0,'candidate_cells':0,'raw_missing_cells':len(queue)},
         'dart_fetch_queue':str(QUEUE.relative_to(ROOT)),'notes':['fin_norm.raw는 독립 원문 근거로 사용하지 않음','DART 키 소진으로 호출하지 않음','설명코드가 UNEXPLAINED인 칸은 예외 등록 제외']}
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    QUEUE.write_text(json.dumps({'created_from':str(INP.relative_to(ROOT)),'run_id':v3['source_run_id'],'rows':queue,'count':len(queue),'db_writes':0},ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'summary':obj['summary'],'queue_count':len(queue),'sha256':hashlib.sha256(OUT.read_bytes()).hexdigest()},ensure_ascii=False))
    conn.close()
if __name__=='__main__': main()
