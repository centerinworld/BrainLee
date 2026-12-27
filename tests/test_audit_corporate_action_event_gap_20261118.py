import json, sqlite3, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts/review/audit_corporate_action_event_gap_20261118.py"

def make_db(path, missing=False):
    c = sqlite3.connect(path)
    c.execute("create table dart_disclosures (rcept_no text, stock_code text, rcept_dt text, report_nm text)")
    for t, cols in {"dilution_events":"rcept_no text, stock_code text", "dart_equity_issue_events":"rcept_no text, stock_code text", "corporate_action_events":"evidence_rcept_no text, stock_code text"}.items():
        if not missing: c.execute(f"create table {t} ({cols})")
    c.executemany("insert into dart_disclosures values (?,?,?,?)", [("1","111111","20261118","전환사채권 발행결정"),("2","222222","20261118","신주인수권부사채 발행결정"),("3","333333","20261118","합병결정"),("4","444444","20261118","정정 합병결정"),("5","555555","20261118","사업보고서")])
    if not missing: c.execute("insert into dilution_events values ('1','111111')"); c.execute("insert into dart_equity_issue_events values ('2','222222')")
    c.commit(); c.close()

def run(db, days=365):
    return subprocess.run([sys.executable, str(SCRIPT), "--db-path", str(db), "--days", str(days)], text=True, capture_output=True)

def test_classifications_and_no_writes(tmp_path):
    db=tmp_path/'x.db'; make_db(db); before=db.read_bytes(); r=run(db); assert r.returncode==0; out=json.loads(r.stdout); assert out['counts']=={'correction_or_withdrawal':1,'disclosure_only':1,'recorded_linked':2,'unsupported_family':1}; assert out['db_writes']==out['write_proposals']==0; assert db.read_bytes()==before

def test_missing_table_fail_closed(tmp_path):
    db=tmp_path/'x.db'; make_db(db, True); r=run(db); assert r.returncode==2; assert json.loads(r.stdout)['status']=='fail_closed'

def test_deterministic(tmp_path):
    db=tmp_path/'x.db'; make_db(db); assert run(db).stdout == run(db).stdout

def test_days_filters_and_linkage_requires_stock_code(tmp_path):
    db=tmp_path/'x.db'; make_db(db)
    c=sqlite3.connect(db)
    c.execute("insert into dart_disclosures values (?,?,?,?)", ('old','666666','20200101','전환사채 발행결정'))
    c.execute("insert into dilution_events values (?,?)", ('1','999999'))
    c.commit(); c.close()
    r=run(db, days=1); out=json.loads(r.stdout)
    assert out['counts']['recorded_linked'] == 2
    assert out['counts']['disclosure_only'] == 1
    assert all(row['rcept_no'] != 'old' for row in out['samples'].get('disclosure_only', []))
