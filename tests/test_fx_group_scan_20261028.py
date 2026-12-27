import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def _scan():
    return json.loads((ROOT/'research_outputs/fx_group_scan_v3_20261028.json').read_text())

def test_q4_derived_row_is_scanned():
    rows=[r for g in _scan()['groups'] for r in g['cells']]
    assert any(r['id']==40572 and r['field']=='net_income' for r in rows)

def test_raw_scale_is_not_krw_scale():
    rows=[r for g in _scan()['groups'] for r in g['cells'] if r['id']==217232]
    assert rows and all(r['state'] != 'RAW_SCALE' for r in rows)

def test_unscanned_group_is_blocked():
    assert any(any(r['state']=='UNSCANNED' for r in g['cells']) for g in _scan()['groups'])

def test_unit_mixed_example_is_not_all_normal():
    rows=[r for g in _scan()['groups'] for r in g['cells'] if r['stock_code']=='900270' and r['year']==2022 and r['fs']=='CFS']
    assert rows and any(r['state'] not in ('KRW_OK','RAW','RAW_SCALE') for r in rows)

def test_applier_uses_o_fs_key():
    p=(ROOT/'scripts/review/apply_fx_v3_bundle1_20261028.py').read_text()
    assert "x['fs']" in p and "report_type') or 'CFS'" not in p

def test_applier_requires_fs_key():
    p=(ROOT/'scripts/review/apply_fx_v3_bundle1_20261028.py').read_text()
    assert "if not x.get('fs')" in p and 'MISSING_FS' in p

def test_shared_fin_checks_module_exports_group_and_unit_checks():
    import fin_checks
    assert callable(fin_checks.check_financial_groups)
    assert callable(fin_checks.check_units)
