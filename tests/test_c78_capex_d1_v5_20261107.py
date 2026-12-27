import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_capex_d1_exception_v5_20261107.json'
def test_six_and_two_handoff():
 x=json.loads(P.read_text()); assert x['candidate_count']==6; assert len(x['excluded_059090_handoff']['rows'])==2; assert x['assertions']['component_assert_all']
def test_dry_run_new_six():
 x=json.loads(P.read_text()); assert x['registration_dry_run']['diff']['new']==6 and x['db_writes']==0
