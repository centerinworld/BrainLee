import json, subprocess, sys
from pathlib import Path
SCRIPT=Path(__file__).parents[1]/'scripts/review/audit_canonical_ledger_drift_20261029.py'
def row(field='revenue',value=10,**kw): return {'stock':'000001','year':2025,'quarter':1,'statement_scope':'CFS','field':field,'unit':'KRW','source':'dart:v1','value':value,**kw}
def run(tmp,l,c):
    a=tmp/'l.json'; b=tmp/'c.json'; a.write_text(json.dumps(l)); b.write_text(json.dumps(c));
    return json.loads(subprocess.check_output([sys.executable,str(SCRIPT),'--ledger-file',str(a),'--canonical-file',str(b)]))
def test_classes_repeat_and_no_side_effect(tmp_path):
    out=run(tmp_path,[row(),row('net_income',1),row('total_assets',2),row('eps',3),row('bps',4)],[row(),row('net_income',2),row('total_assets',2),row('eps',3,source='dart:v2'),row('dps',5)])
    assert set(out['counts'])=={'match','value_drift','scope_mismatch','missing_canonical','missing_ledger'}; assert out['db_writes']==out['network_calls']==0
    assert out==run(tmp_path,[row(),row('net_income',1),row('total_assets',2),row('eps',3),row('bps',4)],[row(),row('net_income',2),row('total_assets',2),row('eps',3,source='dart:v2'),row('dps',5)])
def test_duplicate_fail_closed(tmp_path):
    assert run(tmp_path,[row(),row()],[row()])['records'][0]['classification']=='ambiguous_duplicate'

def test_hashes_are_order_independent(tmp_path):
    a=[row(),row('net_income',2),row('total_assets',3)]
    b=list(reversed(a))
    assert run(tmp_path,a,a)['input_hashes']==run(tmp_path,b,b)['input_hashes']

def test_db_old_schema_is_read_only_and_compatible(tmp_path):
    db=tmp_path/'old.sqlite'
    import sqlite3
    con=sqlite3.connect(db)
    for table in ('financial_data','canonical_financial_data'):
        con.execute(f'''CREATE TABLE {table} (stock_code TEXT, year INT, quarter INT,
            report_type TEXT, revenue REAL, operating_profit REAL, net_income REAL,
            total_assets REAL, total_liabilities REAL, total_equity REAL)''')
        con.execute(f"INSERT INTO {table} VALUES ('000001',2025,1,'CFS',10,NULL,NULL,NULL,NULL,NULL)")
    con.commit(); con.close()
    out=json.loads(subprocess.check_output([sys.executable,str(SCRIPT),'--db',str(db)]))
    assert out['counts']=={'match':1}
    con=sqlite3.connect(db); assert con.execute("SELECT COUNT(*) FROM financial_data").fetchone()[0]==1; con.close()
