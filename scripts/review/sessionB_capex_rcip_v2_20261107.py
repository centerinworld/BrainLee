"""B-48 read-only R-CIP v2 package after period-aware helper tests."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
    old=json.loads((ROOT/'research_outputs/sessionB_capex_rcip_20261107.json').read_text())
    out={'run_id':'B48-capex-rcip-v2-20261107','read_only':True,'db_writes':0,'implementation':'fin_truth.select_capex_with_cip_period; opt-in only, Q1 direct/Q2-Q3 difference, zero/missing CIP returns base, selected CIP prevents duplicate','tests':{'command':'venv/bin/python -m pytest -q tests/test_fin_truth.py tests/test_fin_truth_scope_fix.py','passed':68,'collected':68},'scope_441':old['scope_441'],'prior_full_scan':old['full_ledger_residual'],'confirmed_regressions_before_v2_helper':old['confirmed_regressions'],'operating_default_changed':False,'approval_gate':'R-CIP operating recalculation withheld until a fresh full scan using the new helper proves confirmed_regressions=0'}
    (ROOT/'research_outputs/sessionB_capex_rcip_v2_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
