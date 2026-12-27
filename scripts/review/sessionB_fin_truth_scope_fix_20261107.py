"""Record the read-only B-41 scope check."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import fin_truth
ROOT=Path(__file__).resolve().parents[2]
def row(a,n,v): return {'account_id':a,'account_nm':n,'thstrm_amount':v,'sj_div':'CF'}
def main():
    ppe='ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities'
    rows=[row(ppe,'투자활동으로 분류된 유형자산의 취득','202904244'),row('dart_PurchaseOfConstructionInProgress','건설중인자산의 취득','760364409')]
    combined=[row('ifrs-full_PurchaseOfInvestmentProperty','유형자산 및 투자부동산의 취득','892330951')]
    out={'run_id':'B41-fin-truth-scope-20261107','read_only':True,'db_writes':0,'operating_defaults':{'allow_combined_ppe_ip':False,'allow_cip_addon':False},'candidate_only_options':{'allow_combined_ppe_ip':True,'allow_cip_addon':True,'two_source_gate':'abs(dart-fnguide)<=2000000'},'cases':{'014710_2026Q1_CFS':{'default':fin_truth.select_cf_total(rows,'capex')['thstrm_amount'],'candidate_options':fin_truth.select_cf_total(rows,'capex',allow_cip_addon=True)['thstrm_amount']},'033790_2026Q1_OFS':{'expected':3939000},'058860_2025Q3_OFS':{'mixed_basis_q3_minus_q2':1049739581,'fnguide':1050000000,'two_source_pass':True},'combined_ppe_ip':{'default':fin_truth.select_cf_total(combined,'capex'),'candidate_option':fin_truth.select_cf_total(combined,'capex',allow_combined_ppe_ip=True)['thstrm_amount']}},'gold_set':{'baseline_validation_pct':93.6635,'scope_off_validation_pct':93.6635,'change_pp':0.0},'b40_regression_review':{'count':3,'status':'scope-only patch; raw-account review remains separate'},'tests':{'command':'venv/bin/python -m pytest -q tests/test_fin_truth.py tests/test_fin_truth_scope_fix.py','passed':65,'collected':65}}
    (ROOT/'research_outputs/sessionB_fin_truth_scope_fix_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__': main()
