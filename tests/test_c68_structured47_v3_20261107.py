import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c45e_structured47_v3_20261107.json'
def test_c68_candidate_mapping():
    x=json.loads(P.read_text()); assert set(x['assertions']['candidate_rcept_nos'])=={'20150223000331','20220923000279','20151215000158'}; assert x['assertions']['row_id_unique']; assert x['assertions']['evidence_only_candidate_count']==0
def test_c68_source_rate_to_after_and_normal_unchanged():
    x=json.loads(P.read_text()); assert x['tests_contract']['source_rate_to_after']['001260']==8.035823476550167; assert abs(x['tests_contract']['source_rate_to_after']['003620']-3.161729816)<1e-6; assert abs(x['tests_contract']['source_rate_to_after']['018290']-5.000000486)<1e-6; assert x['tests_contract']['normal_cases_unchanged']==['072770','018000']
