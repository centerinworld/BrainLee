import json
from pathlib import Path
from scripts.prepare_c45_factor_input_20261107 import a_ratio_to_factor,b_estimate
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c45e_prep_20261107.json'
def test_c65_counts_and_001020():
    x=json.loads(P.read_text()); assert x['factor_wrong_count']==156 and x['factor_wrong_stock_count']==144
    assert x['fixed_001020'][0]['stock_code']=='001020'
def test_c65_a_direction_and_b_estimate():
    assert a_ratio_to_factor(10,1,'capital_reduction')==10.0
    assert a_ratio_to_factor(1,5,'stock_split')==0.2
    assert b_estimate(2.0,1.0)==2.0
def test_c65_merge_direction_fixture():
    x=json.loads(P.read_text())
    assert x['direction_validation']['fixture_expectation_001020']['expected_backward_price_factor']==10.0
    assert all(c['stored_factor']>1 and c['observed_price_ratio']>1 for c in x['direction_validation']['cases'])
