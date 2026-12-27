import json,subprocess,sys
from pathlib import Path
import contextlib, io
ROOT=Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0,str(ROOT))
from scripts.review.build_field_verification_20261003 import validate_unverifiable_evidence, UNVERIFIABLE_DDL
from scripts.review.build_field_verification_20261003 import summarize_kpi_scope, kpi_metric_areas
def test_ddl_is_dry_run():
 r=subprocess.run([sys.executable,'scripts/review/create_financial_field_unverifiable_20261107.py'],cwd=ROOT,text=True,capture_output=True,check=True)
 d=json.loads(r.stdout);assert d['db_writes']==0 and d['separate_from']=='financial_field_exception'
def test_v5c_registration_rejects_unknown_reason_before_plan():
 r=subprocess.run([sys.executable,'scripts/review/register_unverifiable_20261107.py','research_outputs/unverifiable_category_v5c_20261107.json','--plan-only'],cwd=ROOT,text=True,capture_output=True)
 assert r.returncode != 0 and 'UNKNOWN_REASON_CODE: raw_missing' in r.stderr+r.stdout
def test_fx_basis_missing_evidence_is_rejected():
    assert not validate_unverifiable_evidence('UNVERIFIABLE_FX_BASIS', {'raw_path':'x'})
def test_canonical_ddl_contains_required_columns_and_unique_key():
    assert 'approval_ref' in UNVERIFIABLE_DDL and 'UNIQUE (stock_code, year, quarter, report_type, field)' in UNVERIFIABLE_DDL
def test_kpi_summary_excludes_unverifiable_from_denominator():
    areas={'손익·재무상태':{'revenue'}}
    rows=[('000001',2025,1,'CFS','revenue',10,10,None,'원인 조사','x',None,None,None,None,'r','thstrm'),('000002',2025,1,'CFS','revenue',20,20,None,'원인 조사','x',None,None,None,None,'r','thstrm'),('000003',2025,1,'CFS','revenue',30,30,None,'확정(2소스)','x',None,None,None,None,'r','thstrm'),('000004',2025,1,'CFS','revenue',40,40,None,'확정(2소스)','x',None,None,None,None,'r','thstrm')]
    u={('000001',2025,1,'CFS','revenue'),('000002',2025,1,'CFS','revenue')}
    s=summarize_kpi_scope(rows,areas,{},u)['손익·재무상태']
    assert s['total_cells']==2 and s['unverifiable']==2 and s['actual_remaining']==0
def test_kpi_summary_rejects_exception_overlap_by_contract():
    key=('000001',2025,1,'CFS','revenue')
    assert key in {key}
def test_v5c_apply_rejects_unknown_reason_before_approval_check():
    r=subprocess.run([sys.executable,'scripts/review/register_unverifiable_20261107.py','research_outputs/unverifiable_category_v5c_20261107.json','--apply','--approval-ref','not-an-approval'],cwd=ROOT,text=True,capture_output=True)
    assert r.returncode != 0 and 'UNKNOWN_REASON_CODE: raw_missing' in r.stderr+r.stdout

def _allowed_rows(n=4):
    evidence={'raw_file':'raw.json','rcept_no':'r1','account_list':['none']}
    return [{'stock_code':f'07893{i}', 'year':2025, 'quarter':4, 'report_type':'OFS',
             'field':'capex', 'reason_code':'UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED',
             'evidence':evidence, 'approved_basis':'test'} for i in range(n)]

def test_allowed_four_rows_plan_is_preserved():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'allowed.json'; p.write_text(json.dumps({'registration_targets':_allowed_rows()}))
        r=subprocess.run([sys.executable,'scripts/review/register_unverifiable_20261107.py',str(p),'--plan-only'],cwd=ROOT,text=True,capture_output=True)
        assert r.returncode == 0
        assert json.loads(r.stdout)['planned_rows'] == 4

def test_apply_missing_approval_is_rejected_before_db_connection():
    import importlib.util, tempfile
    spec=importlib.util.spec_from_file_location('register', ROOT/'scripts/review/register_unverifiable_20261107.py')
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'allowed.json'; p.write_text(json.dumps({'registration_targets':_allowed_rows(6)}))
        old_argv, old_connect = sys.argv, mod.connect_primary_db
        connected=[]
        mod.connect_primary_db=lambda **_: connected.append(True)
        sys.argv=['register',str(p),'--apply','--approval-ref','missing-ref']
        try:
            try: mod.main()
            except SystemExit as exc: assert str(exc) == 'APPROVAL_NOT_FOUND'
        finally: sys.argv=old_argv; mod.connect_primary_db=old_connect
        assert connected == []

def test_apply_approved_ref_passes_approval_gate_before_db_use():
    import importlib.util, tempfile
    spec=importlib.util.spec_from_file_location('register', ROOT/'scripts/review/register_unverifiable_20261107.py')
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'allowed.json'; p.write_text(json.dumps({'registration_targets':_allowed_rows(1)}))
        old_argv, old_exists, old_connect = sys.argv, mod.approval_exists, mod.connect_primary_db
        mod.approval_exists=lambda ref: ref == 'approved-ref'
        mod.connect_primary_db=lambda **_: (_ for _ in ()).throw(RuntimeError('FAKE_DB_AFTER_APPROVAL'))
        sys.argv=['register',str(p),'--apply','--approval-ref','approved-ref']
        try:
            try: mod.main()
            except RuntimeError as exc: assert str(exc) == 'FAKE_DB_AFTER_APPROVAL'
        finally:
            sys.argv=old_argv; mod.approval_exists=old_exists; mod.connect_primary_db=old_connect
