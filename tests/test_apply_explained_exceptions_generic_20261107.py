import json, sqlite3
from pathlib import Path
from scripts.review.apply_explained_exceptions_generic_20261107 import validate_content, validate_readback, approval_ok, rows_and_hash, insert_rows_and_readback, BASIS, connect_primary_db
ROOT=Path(__file__).resolve().parents[1]
def rows(): return json.loads((ROOT/'research_outputs/sessionC_capex_d1_exception_v5_20261107.json').read_text())['rows'][:2]
def test_hash_and_normal_readback():
 r=rows(); got={tuple(map(str,x['key'])):('FNGUIDE_ONLY_DIFF','D-1 조건부 승인(사용자 10-09)',x['db_value'],x['fnguide_value']) for x in r}; assert validate_readback(r,got)==2; assert validate_content(r,got)==2
def test_content_mismatch_and_partial():
 r=rows(); k=tuple(map(str,r[0]['key'])); good={k:('FNGUIDE_ONLY_DIFF','D-1 조건부 승인(사용자 10-09)',r[0]['db_value'],r[0]['fnguide_value'])}
 try: validate_content(r,good); assert False
 except RuntimeError as e: assert str(e)=='PARTIAL_KEYS_EXIST'
 bad={tuple(map(str,x['key'])):('FNGUIDE_ONLY_DIFF','bad',x['db_value'],x['fnguide_value']) for x in r}
 try: validate_content(r,bad); assert False
 except RuntimeError as e: assert str(e)=='CONTENT_MISMATCH'
def test_approval_sqlite_fixture():
 p=Path('/tmp/c80_approval.sqlite')
 try: p.unlink()
 except FileNotFoundError: pass
 c=sqlite3.connect(p); c.execute('create table approvals(approval_ref text, decision text)'); c.execute("insert into approvals values('ok','approve')"); c.commit(); c.close(); assert approval_ok(p,'ok'); assert not approval_ok(p,'missing')
def test_hash_mutation_stops():
 d=json.loads((ROOT/'research_outputs/sessionC_capex_d1_exception_v5_20261107.json').read_text()); d['rows'][0]['db_value']=123; _,h=rows_and_hash(d); assert h!=d['exception_hash']
def test_real_db_rollback_replay_readback():
 r=rows(); c=connect_primary_db(readonly=False,timeout=900); c.execute('BEGIN'); run='test_c82_rollback';
 try:
  assert insert_rows_and_readback(c,r,run)==2
  got={tuple(map(str,x[:5])):(x[5],x[6],x[7],x[8]) for x in c.execute("select stock_code,year,quarter,report_type,field,reason_code,approved_basis,db_value,fnguide_value from financial_field_exception where run_id=%s",(run,)).fetchall()}
  assert validate_content(r,got)==2
  c.rollback(); c.execute('BEGIN'); assert c.execute("select count(*) from financial_field_exception where run_id=%s",(run,)).fetchone()[0]==0
 finally: c.rollback(); c.close()
