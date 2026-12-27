import json, sqlite3
from pathlib import Path
import pytest
from db_compat import CompatRow
from scripts.review import retire_stale_exceptions_20261111 as mod

KEY={"stock_code":"095570","year":2026,"quarter":1,"report_type":"CFS","field":"capex_q"}
def setup_db(tmp_path, dbv=1_808_011_000):
    p=tmp_path/'x.db'; c=sqlite3.connect(p)
    c.execute('create table approvals(id integer primary key, approval_ref text, decision text)')
    c.execute('create table financial_field_exception(stock_code text,year int,quarter int,report_type text,field text,reason_code text,db_value real,fnguide_value real,approved_basis text)')
    c.execute('create table cash_flow_data(id int,stock_code text,year int,quarter int,is_annual int,report_type text,capex real,capex_q real,depreciation real)')
    c.execute("insert into cash_flow_data values(1,'095570',2026,1,0,'CFS',null,1808011000,null)")
    c.execute('create table data_fix_log(fixed_at text,table_name text,scope text,row_count int,fix_rule text,old_value_summary text,new_value_summary text,source text,run_id text)')
    c.execute('insert into financial_field_exception values(?,?,?,?,?,?,?,?,?)',(*(KEY[k] for k in mod.KEY_FIELDS),'FNGUIDE_ONLY_DIFF',dbv,1_808_000_000,'basis'))
    c.commit(); c.close(); return p
def package(tmp_path, row=None):
    row={**KEY,'db_value':1_808_011_000,'fnguide_value':1_808_000_000,'exception_row':{'reason_code':'FNGUIDE_ONLY_DIFF'},'approval_number':107,**(row or {})}
    p=tmp_path/'c.json'; p.write_text(json.dumps({'rows':[row]},ensure_ascii=False)); return p, mod.rows_hash([row])
def test_dry_run_unchanged(tmp_path):
    db=setup_db(tmp_path); p,h=package(tmp_path); before=sqlite3.connect(db).execute('select count(*) from financial_field_exception').fetchone()[0]
    out=mod.run(p,h,'x',db_path=str(db),approval_db_path=str(db)); assert out['rollback'] and out['planned']==1
    assert sqlite3.connect(db).execute('select count(*) from financial_field_exception').fetchone()[0]==before
def test_apply_without_approval_rejected(tmp_path):
    db=setup_db(tmp_path); p,h=package(tmp_path)
    with pytest.raises(SystemExit, match='APPROVAL_NOT_FOUND'): mod.run(p,h,'missing',apply=True,db_path=str(db),approval_db_path=str(db))
def test_mismatch_rejected(tmp_path):
    db=setup_db(tmp_path); p,h=package(tmp_path,{'fnguide_value':1_000_000_000});
    with pytest.raises(SystemExit, match='DB_FNGUIDE_MISMATCH'): mod.run(p,h,'x',db_path=str(db),approval_db_path=str(db))

def test_live_value_missing_and_stale(tmp_path):
    db=setup_db(tmp_path); p,h=package(tmp_path, {'db_value': 1808010000})
    with pytest.raises(SystemExit, match='EVIDENCE_STALE'): mod.run(p,h,'x',db_path=str(db),approval_db_path=str(db))
    c=sqlite3.connect(db); c.execute('delete from cash_flow_data'); c.commit(); c.close(); p,h=package(tmp_path)
    with pytest.raises(SystemExit, match='LIVE_VALUE_MISSING'): mod.run(p,h,'x',db_path=str(db),approval_db_path=str(db))
def test_apply_archive_delete_readback(tmp_path):
    db=setup_db(tmp_path); c=sqlite3.connect(db); c.execute("insert into approvals(approval_ref,decision) values('ok','approve')"); c.commit(); c.close()
    p,h=package(tmp_path); out=mod.run(p,h,'ok',apply=True,db_path=str(db),approval_db_path=str(db)); c=sqlite3.connect(db)
    assert out['deleted']==1 and c.execute('select count(*) from financial_field_exception').fetchone()[0]==0 and c.execute('select count(*) from financial_field_exception_retired').fetchone()[0]==1
    assert c.execute('select count(*) from data_fix_log').fetchone()[0] == 1

def test_apply_archive_readback_with_postgres_compat_rows(tmp_path, monkeypatch):
    db=setup_db(tmp_path); c=sqlite3.connect(db); c.execute("insert into approvals(approval_ref,decision) values('ok','approve')"); c.commit(); c.close()

    def connect_with_compat_rows(db_path):
        conn=sqlite3.connect(db_path)
        conn.row_factory=lambda cursor, values: CompatRow([col[0] for col in cursor.description], values)
        return conn

    monkeypatch.setattr(mod, '_connect', connect_with_compat_rows)
    p,h=package(tmp_path)
    out=mod.run(p,h,'ok',apply=True,db_path=str(db),approval_db_path=str(db))

    c=sqlite3.connect(db)
    assert out['readback']==1
    assert c.execute('select count(*) from financial_field_exception').fetchone()[0] == 0
    assert c.execute('select count(*) from financial_field_exception_retired').fetchone()[0] == 1
def test_hash_mismatch(tmp_path):
    db=setup_db(tmp_path); p,_=package(tmp_path)
    with pytest.raises(SystemExit, match='CANDIDATE_HASH'): mod.run(p,'0'*64,'x',db_path=str(db),approval_db_path=str(db))

def test_failure_rolls_back_and_rerun_is_rejected(tmp_path):
    db=setup_db(tmp_path); c=sqlite3.connect(db); c.execute("insert into approvals(approval_ref,decision) values('ok','approve')"); c.commit(); c.close()
    p,h=package(tmp_path)
    bad=json.loads(p.read_text()); bad['rows'].append({**bad['rows'][0], 'stock_code':'999999'}); badp=tmp_path/'bad.json'; badp.write_text(json.dumps(bad)); badh=mod.rows_hash(bad['rows'])
    with pytest.raises(SystemExit, match='EXCEPTION_ROW_COUNT'): mod.run(badp,badh,'ok',apply=True,db_path=str(db),approval_db_path=str(db))
    c=sqlite3.connect(db); assert c.execute('select count(*) from financial_field_exception').fetchone()[0] == 1; c.close()
    mod.run(p,h,'ok',apply=True,db_path=str(db),approval_db_path=str(db))
    with pytest.raises(SystemExit, match='ALREADY_RETIRED'): mod.run(p,h,'ok',apply=True,db_path=str(db),approval_db_path=str(db))
