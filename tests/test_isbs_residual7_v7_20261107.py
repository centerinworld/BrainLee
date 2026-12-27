import json
from pathlib import Path
def test_safe_update_protection_evidence():
 d=json.loads((Path(__file__).parents[1]/'research_outputs/sessionA_isbs_residual7_v7_20261107.json').read_text())
 assert d['safe_update_protection_check']['result']=={'updated':False,'protected':True,'reason':'data_fix_log'}
 assert d['safe_update_protection_check']['db_writes']==0
