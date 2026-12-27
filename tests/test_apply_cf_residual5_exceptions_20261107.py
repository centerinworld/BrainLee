import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_contract_has_five_d1_rows_and_exact_approval_hash():
    d=json.loads((ROOT/'research_outputs/sessionA_residual12_handoff_v2_20261107.json').read_text())
    assert d['registration_dry_run']['exception_hash']=='8252c8b8b717ec2692d0ff3f2b4a82b0348883cb906803f603e528cf06c027e7'
    assert len(d['registration_dry_run']['planned_rows'])==5
    assert all(r['reason_code']=='FNGUIDE_ONLY_DIFF' and r['approved_basis']=='D-1 조건부 승인(사용자 10-09)' for r in d['registration_dry_run']['planned_rows'])

def test_apply_script_is_fail_closed_and_audited():
    s=(ROOT/'scripts/review/apply_cf_residual5_exceptions_20261107.py').read_text()
    assert 'approval_ref' in s and 'pg_try_advisory_lock' in (ROOT/'scripts/review/fixlog_concurrency.py').read_text()
    assert 'data_fix_log' in s and 'readback' in s
