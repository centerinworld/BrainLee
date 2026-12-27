import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_dup19_evidence_20261107.json'
def test_c62_has_19_cells_and_sample_group():
    x=json.loads(P.read_text()); assert x['target_cell_count']==19
    assert any(tuple(e['key'])==('021820',2016,None,True,'CFS') for e in x['evidence'])
def test_c62_read_only_and_row_evidence():
    x=json.loads(P.read_text()); assert x['read_only'] and x['db_writes']==0
    assert all('rows' in e and 'dart_evidence' in e for e in x['evidence'])
