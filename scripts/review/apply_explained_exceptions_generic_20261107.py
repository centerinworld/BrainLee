#!/usr/bin/env python3
import argparse, hashlib, json, sqlite3, sys, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
ROOT=Path(__file__).resolve().parents[2]; BUS=ROOT.parent/'agent_orchestrator/agent_bus.db'; BASIS='D-1 조건부 승인(사용자 10-09)'
def rows_and_hash(d):
    rows=d.get('rows') or d.get('candidates') or d.get('registration_rows')
    if not rows: raise ValueError('NO_ROWS')
    return rows, hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def validate_content(rows, existing, basis=BASIS):
    expected={tuple(map(str,r['key'][:5])):r for r in rows}
    for k in expected:
        got=existing.get(k)
        if got is None: raise RuntimeError('PARTIAL_KEYS_EXIST')
        if got[0] != 'FNGUIDE_ONLY_DIFF' or got[1] != basis or got[2] != expected[k].get('db_value') or got[3] != expected[k].get('fnguide_value'):
            raise RuntimeError('CONTENT_MISMATCH')
    return len(expected)
def validate_readback(rows, got, basis=BASIS):
    expected={tuple(map(str,r['key'][:5])):r for r in rows}; assert set(got)==set(expected)
    for k,v in got.items():
        assert v[0]=='FNGUIDE_ONLY_DIFF' and v[1]==basis and v[2]==expected[k].get('db_value') and v[3]==expected[k].get('fnguide_value')
    return len(got)
def approval_ok(path, ref):
    b=sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True); ok=b.execute("select 1 from approvals where approval_ref=? and decision='approve'",(ref,)).fetchone(); b.close(); return bool(ok)
def insert_rows_and_readback(c, rows, run):
    for r in rows:
        k=r['key']; c.execute('insert into financial_field_exception(stock_code,year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,naver_value,exclusion_reason,approved_basis,run_id,created_at) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,current_timestamp)',tuple(k)+('FNGUIDE_ONLY_DIFF',json.dumps(r.get('raw_evidence') or {},ensure_ascii=False),r.get('db_value'),r.get('fnguide_value'),r.get('naver_value'),'D-1',BASIS,run))
    got={tuple(map(str,x[:5])):(x[5],x[6],x[7],x[8]) for x in c.execute("select stock_code,year,quarter,report_type,field,reason_code,approved_basis,db_value,fnguide_value from financial_field_exception where run_id=%s",(run,)).fetchall()}
    return validate_readback(rows,got)
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--input',required=True); ap.add_argument('--exception-hash',required=True); ap.add_argument('--approval-ref',required=True); ap.add_argument('--approval-db',default=str(BUS)); ap.add_argument('--apply',action='store_true'); a=ap.parse_args()
    d=json.loads(Path(a.input).read_text()); rows,h=rows_and_hash(d); assert h==a.exception_hash, 'HASH_MISMATCH'
    keys=[tuple(r['key'][:5]) for r in rows]; assert len(keys)==len(set(keys)), 'DUPLICATE_KEYS'
    c=connect_primary_db(readonly=False,timeout=900); locked=False; run='generic_exception_'+uuid.uuid4().hex[:12]
    try:
        if a.apply:
            assert approval_ok(a.approval_db,a.approval_ref), 'APPROVAL_NOT_FOUND'
        acquire_global_write_lock(c); locked=True; c.execute('BEGIN')
        ph='%s'; existing=set(tuple(map(str,x)) for x in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where (stock_code,year,quarter,report_type,field) in (%s)" % ','.join(['(%s,%s,%s,%s,%s)']*len(keys)),[v for k in keys for v in k]).fetchall())
        expected={tuple(map(str,k)) for k in keys}
        if existing and existing != expected: raise RuntimeError('PARTIAL_KEYS_EXIST')
        if existing==expected:
            existing_rows={tuple(map(str,x[:5])):(x[5],x[6],x[7],x[8]) for x in c.execute("select stock_code,year,quarter,report_type,field,reason_code,approved_basis,db_value,fnguide_value from financial_field_exception where (stock_code,year,quarter,report_type,field) in (%s)" % ','.join(['(%s,%s,%s,%s,%s)']*len(keys)),[v for k in keys for v in k]).fetchall()}
            rb=validate_content(rows,existing_rows); result={'mode':'replay','inserted_rows':0,'already_present':len(existing),'readback':rb,'readback_matching':rb,'readback_total':len(rows),'db_writes':0,'exception_hash':h,'backup':'none(insert-only)','rollback_method':'DELETE WHERE run_id'}
        else:
            for r in rows:
                k=r['key']; c.execute('insert into financial_field_exception(stock_code,year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,naver_value,exclusion_reason,approved_basis,run_id,created_at) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,current_timestamp)',tuple(k)+('FNGUIDE_ONLY_DIFF',json.dumps(r.get('raw_evidence') or r.get('evidence') or {},ensure_ascii=False),r.get('db_value'),r.get('fnguide_value'),r.get('naver_value'),r.get('reason','D-1'),BASIS,run))
            got={tuple(map(str,x[:5])):(x[5],x[6],x[7],x[8]) for x in c.execute("select stock_code,year,quarter,report_type,field,reason_code,approved_basis,db_value,fnguide_value from financial_field_exception where run_id=%s",(run,)).fetchall()}; rb=validate_readback(rows,got); assert rb==len(rows)
            c.execute('insert into data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) values(current_timestamp,%s,%s,%s,%s,%s,%s,%s,%s)',('financial_field_exception','generic D-1 exception registration',len(rows),'FNGUIDE_ONLY_DIFF','NULL',json.dumps({'approval_ref':a.approval_ref,'exception_hash':h}),a.approval_ref,run))
            result={'mode':'apply' if a.apply else 'dry_run','run_id':run,'inserted_rows':len(rows),'readback':rb,'readback_matching':rb,'readback_total':len(rows),'data_fix_log_rows':1,'db_writes':len(rows)+1 if a.apply else 0,'exception_hash':h,'backup':'none(insert-only)','rollback_method':'DELETE WHERE run_id'}
        if a.apply: c.commit()
        else: c.rollback(); result['rolled_back']=True
    except Exception:
        c.rollback(); raise
    finally:
        if locked: release_global_write_lock(c)
        c.close()
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__': main()
