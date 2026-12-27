import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'research_outputs/sessionC_c45e_factor_applied_v3_20261107.json'
def test_c70_apply_and_readback():
    x=json.loads(P.read_text()); assert x['apply_output']['updated_rows']==3 and x['apply_output']['readback']==3; assert len(x['data_fix_log_rows'])==3
def test_c70_adjusted_ratios():
    x=json.loads(P.read_text()); assert all(abs(r['adjusted_ratio']-1)<.06 for r in x['adjusted_price_verification'])
