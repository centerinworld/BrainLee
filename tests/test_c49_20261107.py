import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/review/build_c49_20261107.py'
ARTIFACT = ROOT / 'research_outputs/sessionC_cf39_v3_20261107.json'


def test_requested_null_fill_set_is_twelve_and_no_false_candidate():
    data = json.loads(ARTIFACT.read_text())
    assert data['counts']['A'] == 12
    assert data['counts']['A_candidates'] == 0
    assert len(data['A_holds']) == 12
    assert data['db_writes'] == 0


def test_cash_flow_policy_and_raw_paths_are_explicit():
    text = SCRIPT.read_text()
    assert 'frmtrm_amount' in text
    assert 'thstrm_amount' in text
    assert 'data_raw/dart_fnltt' in text
    assert 'Q4' in text or 'q4' in text.lower()


def test_da_cross_tab_was_executed_and_sums_to_452():
    data = json.loads(ARTIFACT.read_text())
    cross = data['F_da_protected_cross_tab']
    assert cross['protected_total'] == 452
    assert sum(cross['counts'].values()) == 452
    assert set(k.split(':', 1)[0] for k in cross['counts']) <= {
        'fnguide_direct', 'restated_q', 'q2_fix84'
    }
