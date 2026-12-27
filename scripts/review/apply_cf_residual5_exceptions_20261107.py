#!/usr/bin/env python3
"""Apply the approved CF D-1 exceptions; fail closed and idempotent."""
import hashlib, json, sqlite3, sys, uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from fixlog_concurrency import acquire_global_write_lock, release_global_write_lock

ROOT=Path(__file__).resolve().parents[2]
INP=ROOT/'research_outputs/sessionA_residual12_handoff_v2_20261107.json'
REF='agent_consensus_20261107_cf_fx_unexplained5_exception_20261107_v2'
EXPECTED='8252c8b8b717ec2692d0ff3f2b4a82b0348883cb906803f603e528cf06c027e7'
BUS=ROOT.parent/'agent_orchestrator/agent_bus.db'
BASIS='D-1 조건부 승인(사용자 10-09)'

def main():
    d=json.loads(INP.read_text()); assert d['registration_dry_run']['exception_hash']==EXPECTED
    h=hashlib.sha256(json.dumps(d['registration_dry_run']['planned_rows'],ensure_ascii=False,sort_keys=True).encode()).hexdigest(); assert h==EXPECTED
    b=sqlite3.connect('file:'+str(BUS)+'?mode=ro',uri=True); ok=b.execute('select 1 from approvals where approval_ref=? and decision=\'approve\'',(REF,)).fetchone(); b.close(); assert ok, 'APPROVAL_NOT_FOUND'
    c=connect_primary_db(readonly=False,timeout=900); acquire_global_write_lock(c)
    run='cf_exception_'+uuid.uuid4().hex[:12]; inserted=[]; log_rows=0
    try:
        keys=[]
        for r in d['registration_dry_run']['planned_rows']:
            k=tuple(r['key']); keys.append(k)
        existing={tuple(map(str,r)) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where (stock_code,year,quarter,report_type,field) in (%s)" % ','.join(['(%s,%s,%s,%s,%s)']*len(keys)),[v for k in keys for v in k]).fetchall()}
        # A replay is explicitly idempotent: the first run requires overlap=0;
        # a later run reports zero inserts without changing existing records.
        if existing:
            assert len(existing)==5 and existing == set(tuple(map(str,k)) for k in keys)
            c.rollback()
            print(json.dumps({'approval_ref':REF,'mode':'replay','inserted_rows':0,'already_present':5,'readback':5,'data_fix_log_rows':0,'db_writes':0},ensure_ascii=False))
            return
        for r in d['registration_dry_run']['planned_rows']:
            code,y,q,fs,f=r['key']; now='now()'
            c.execute("insert into financial_field_exception(stock_code,year,quarter,report_type,field,reason_code,dart_evidence,db_value,fnguide_value,naver_value,exclusion_reason,approved_basis,run_id,created_at) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,current_timestamp)",(code,y,q,fs,f,'FNGUIDE_ONLY_DIFF',json.dumps(r['evidence'],ensure_ascii=False),r['db_value'],r['fnguide_value'],r.get('naver_value'),'FX 환산 기준 차이; D-1 승인',BASIS,run)); inserted.append(list(r['key']))
        c.execute("insert into data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) values(current_timestamp,%s,%s,%s,%s,%s,%s,%s,%s)",('financial_field_exception','CF residual 5 D-1 registration',5,'FNGUIDE_ONLY_DIFF','NULL',json.dumps({'approval_ref':REF,'exception_hash':EXPECTED}),REF,run)); log_rows=1
        rb=c.execute("select stock_code,year,quarter,report_type,field,reason_code,approved_basis from financial_field_exception where (stock_code,year,quarter,report_type,field) in (%s)" % ','.join(['(%s,%s,%s,%s,%s)']*len(keys)),[v for k in keys for v in k]).fetchall(); assert len(rb)==5 and all(x[5]=='FNGUIDE_ONLY_DIFF' and x[6]==BASIS for x in rb)
        c.commit()
    except Exception:
        c.rollback(); raise
    finally:
        release_global_write_lock(c); c.close()
    print(json.dumps({'approval_ref':REF,'run_id':run,'inserted':inserted,'inserted_rows':len(inserted),'readback':5,'data_fix_log_rows':log_rows,'db_writes':6,'idempotent_replay_expected':0},ensure_ascii=False))
if __name__=='__main__':main()
