import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c45e_structured47_20261107.json'
def test_c66_fixture_and_dry_run():
    x=json.loads(P.read_text()); assert x['fixtures']['001020_expected_factor']==10.0; assert x['dry_run']['applied']==0
def test_c66_normal_cases_invariant():
    x=json.loads(P.read_text()); assert x['fixtures']['normal_cases_unchanged']==['072770','018000']
    prior=json.loads((P.parent/'sessionC_c45e_prep_20261107.json').read_text())
    assert all(c['stored_factor']>1 and c['observed_price_ratio']>1 for c in prior['direction_validation']['cases'])
