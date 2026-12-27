import json
from pathlib import Path
R=Path(__file__).resolve().parents[1]/'research_outputs'
def test_partition_and_hash():
 x=json.loads((R/'sessionC_capex_d1_exception_v3_20261107.json').read_text()); assert x['counts']=={'candidates':9,'excluded5':5}; assert len(x['exception_hash'])==64
def test_dry_run_new_nine():
 x=json.loads((R/'sessionC_capex_d1_exception_v3_20261107.json').read_text()); assert x['registration_dry_run']['diff']['new']==9 and x['db_writes']==0
