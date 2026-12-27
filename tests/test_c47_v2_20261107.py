import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_cf_fx_one_cell_schema():
 p=json.loads((ROOT/'research_outputs/sessionC_cf39_fx_evidence_20261107.json').read_text()); assert len(p['rows'])==39; assert p['rows'][0]['policy_fx_source'].startswith('fin_truth.py:')
def test_q4_formula_recorded():
 p=json.loads((ROOT/'research_outputs/sessionC_cf39_fx_evidence_20261107.json').read_text()); assert 'Q4=연간−Q3 누적' in p['rows'][0]['formula']
def test_da_snapshot_cross_tab_preserved():
 p=json.loads((ROOT/'research_outputs/sessionC_da_protected452_v2_20261107.json').read_text()); assert p['da_protected_total']==452; assert p['da_protected_cross_tab']
