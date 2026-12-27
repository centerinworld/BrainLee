import sqlite3
import os
import subprocess
import pytest
from scripts.ops.guarded_cell_apply import validate,preflight,apply_rows,rollback,readback_run,equal_for_type
def db():
 c=sqlite3.connect(':memory:'); c.execute('create table financial_data(id integer primary key,stock_code text,year int,quarter int,is_annual bool,report_type text,revenue numeric,eps numeric)'); return c
def real_db():
 c=sqlite3.connect(':memory:'); c.execute('create table financial_data(id integer primary key,stock_code text,year int,quarter int,is_annual bool,report_type text,revenue REAL,eps double precision)'); return c
def row(**kw):
 d=dict(op='INSERT',table='financial_data',stock_code='1',year='2024',quarter='3',is_annual='false',report_type='CFS',field='revenue',after='1.0',before='',row_id='',evidence_json='{}',source_job='T'); d.update(kw); return d
def test_group_duplicate(): _,p,_=validate([row(),row()]); assert any('duplicate' in x for x in p)

def test_real_float32_readback_tolerance_and_double_precision():
 assert equal_for_type(2470859600, 2470859500, 'real')
 assert equal_for_type(120733195000, 120733200000, 'REAL')
 assert not equal_for_type(2470859600, 2480000000, 'float4')
 assert equal_for_type(1.0, 1.5, 'double precision')
 c=real_db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',2470859600,1.0)")
 assert c.execute('select revenue from financial_data').fetchone()[0] == 2470859600.0
 assert equal_for_type(c.execute('select revenue from financial_data').fetchone()[0], 2470859500, 'real')
def test_null_refusal():
 c=db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',2,null)"); _,p,_=preflight(c,[row(op='UPDATE_NULL_ONLY',row_id='1')]); assert any('non-NULL' in x for x in p)
def test_apply_readback_and_rollback(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.setenv('OWNER_APPLY_TOKEN','YES-'+__import__('datetime').date.today().strftime('%Y%m%d')); c=db(); run,p=apply_rows(c,[row(field='revenue',after='1.6'),row(field='eps',after='2.0')],'A'); assert run and not p; assert c.execute('select revenue,eps from financial_data').fetchone()==(1.6,2); assert rollback(c,run)==1; assert c.execute('select count(*) from financial_data').fetchone()[0]==0
def test_update_null_rollback(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.setenv('OWNER_APPLY_TOKEN','YES-'+__import__('datetime').date.today().strftime('%Y%m%d')); c=db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',null,null)"); run,p=apply_rows(c,[row(op='UPDATE_NULL_ONLY',row_id='1',field='revenue',after='3.5')],'A'); assert not p; assert rollback(c,run)==1; assert c.execute('select revenue from financial_data where id=1').fetchone()[0] is None

def test_real_guarded_update_uses_float32_equality(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.setenv('OWNER_APPLY_TOKEN','YES-'+__import__('datetime').date.today().strftime('%Y%m%d'))
 c=real_db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',6566446000,1.0)")
 run,p=apply_rows(c,[row(op='UPDATE_GUARDED',row_id='1',field='revenue',before='6566446080',after='7.5')],'A')
 assert run and not p; assert c.execute('select revenue from financial_data where id=1').fetchone()[0] == 7.5

def test_real_guarded_update_rejects_mismatched_before(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.setenv('OWNER_APPLY_TOKEN','YES-'+__import__('datetime').date.today().strftime('%Y%m%d'))
 c=real_db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',6566446000,1.0)")
 run,p=apply_rows(c,[row(op='UPDATE_GUARDED',row_id='1',field='revenue',before='6500000000',after='7.5')],'A')
 assert run is None and any('old-value mismatch' in problem for problem in p)

def test_skip_equal_only_existing_non_null(monkeypatch):
 monkeypatch.setenv('GUARDED_SKIP_EQUAL','1')
 from scripts.ops.guarded_cell_apply import skip_existing_equal
 c=db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',3.5,null)")
 equal, skipped = skip_existing_equal(c, [row(op='UPDATE_NULL_ONLY', row_id='1', after='3.5')])
 assert equal == [] and skipped == 1
 missing, skipped = skip_existing_equal(c, [row(op='INSERT', stock_code='2', row_id='', after='3.5')])
 assert len(missing) == 1 and skipped == 0
 c.execute("update financial_data set revenue=null where id=1")
 null_target, skipped = skip_existing_equal(c, [row(op='UPDATE_NULL_ONLY', row_id='1', after='3.5')])
 assert len(null_target) == 1 and skipped == 0

def test_skip_equal_expands_values_json_inserts(monkeypatch):
 monkeypatch.setenv('GUARDED_SKIP_EQUAL','1')
 from scripts.ops.guarded_cell_apply import expand, skip_existing_equal
 c=db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',3.5,null)")
 raw=[row(field='', after='', values_json='{"revenue": 3.5, "eps": 2.0}', stock_code='1')]
 expanded=expand(raw)
 kept, skipped = skip_existing_equal(c, expanded)
 assert len(kept) == 1 and kept[0]['field'] == 'eps' and skipped == 1

def test_skip_equal_preserves_guarded_delete_wildcard(monkeypatch):
 monkeypatch.setenv('GUARDED_SKIP_EQUAL','1')
 from scripts.ops.guarded_cell_apply import skip_existing_equal
 c=db(); c.execute("insert into financial_data values(1,'1',2024,3,0,'CFS',3.5,null)")
 delete=row(op='DELETE_GUARDED', field='*', row_id='1')
 kept, skipped = skip_existing_equal(c, [delete])
 assert kept == [delete] and skipped == 0

def test_readback_mismatch_auto_rolls_back(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.setenv('OWNER_APPLY_TOKEN','YES-'+__import__('datetime').date.today().strftime('%Y%m%d')); c=db(); raw=[row(field='revenue',after='1.6')]; run,p=apply_rows(c,raw,'A'); assert not p; c.execute("update financial_data set revenue=9 where stock_code='1'"); c.commit(); mismatches=readback_run(c,raw,run); assert mismatches; assert c.execute('select count(*) from financial_data').fetchone()[0]==0

def test_apply_requires_owner_token(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.delenv('OWNER_APPLY_TOKEN', raising=False); c=db()
 try: apply_rows(c,[row()], 'A')
 except RuntimeError as exc: assert 'reason=OWNER_APPLY_TOKEN' in str(exc)
 else: assert False
 assert c.execute('select count(*) from financial_data').fetchone()[0] == 0

def test_apply_requires_existing_approval_reference(monkeypatch):
 monkeypatch.setenv('CELL_APPLY_CONFIRM','APPLY'); monkeypatch.setenv('OWNER_APPLY_TOKEN','YES-'+__import__('datetime').date.today().strftime('%Y%m%d')); c=db()
 with pytest.raises(RuntimeError, match='approval-ref is required'):
  apply_rows(c,[row()], '')
 assert c.execute('select count(*) from financial_data').fetchone()[0] == 0

@pytest.mark.parametrize("stock_code", ["008120", "0155E0", "000150", "0004V0"])
def test_textual_stock_codes_round_trip(stock_code):
 c=db(); raw=[row(stock_code=stock_code, field='revenue', after='1.0')]
 rows, problems, _ = preflight(c, raw)
 assert not problems
 assert rows[0]["stock_code"] == stock_code

def test_legacy_owner_wrapper_refuses_without_touching_sqlite(tmp_path):
    wrapper = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'ops', 'guarded_cell_apply_owner.sh')
    env = os.environ.copy()
    env['HOME'] = str(tmp_path)
    result = subprocess.run([wrapper, 'apply', str(tmp_path / 'candidates.csv')], cwd=tmp_path,
                            env=env, text=True, capture_output=True)
    assert result.returncode != 0
    assert 'REFUSED' in result.stderr
    assert 'owner_bundle_template.sh' in result.stderr
    assert not list(tmp_path.glob('*.db'))
