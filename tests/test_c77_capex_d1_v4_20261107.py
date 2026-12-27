import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_capex_d1_exception_v4_20261107.json'
def test_eight_and_component_assert():
 x=json.loads(P.read_text()); assert x['candidate_count']==8; assert x['assertions']['component_assert_all']; assert len(x['excluded_072770']['rows'])==1
def test_registration_dry_run():
 x=json.loads(P.read_text()); assert x['registration_dry_run']['diff']['new']==8 and x['db_writes']==0
