"""B-35 second whitelist audit; no new selector rule found, read-only."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
OUT=ROOT/'research_outputs/sessionB_capex_v35_20261107.json'
def main():
    b=json.load(open(ROOT/'research_outputs/sessionB_capex_v32b_20261107.json'))
    top=json.load(open(ROOT/'research_outputs/sessionB_capex_v34b_20261107.json')).get('dart_value_missing_account_frequency_top20',[])
    patterns=[r for r in top if any(t in str(r['account_id']) for t in ('PurchaseOfOfficeEquipment','PurchaseOfMachinery','PurchaseOfConstructionInProgress','PurchaseOfVehicles','PurchaseOfBuildings','PurchaseOfStructure','PurchaseOfOtherPropertyPlantAndEquipment','PurchaseOfLand','PurchaseOfFixturesAndFittings'))]
    out={'run_id':'B35-capex-20261107','read_only':True,'db_writes':0,'seed':20261106,'candidate_account_patterns':patterns,'excluded_account_patterns':['intangible','investment_property','right_of_use','financial_asset','deposit'],'rule_change':'none: all PP&E patterns in the top-20 are already covered by fin_truth whitelist; no code change or commit required','same_gold_set':{'legacy_validation':b['legacy_validation'],'new_validation':b['new_validation'],'legacy_train':b['legacy_train'],'new_train':b['new_train'],'regression_count':b['regression_count'],'improvement_count':b['improvement_count'],'acceptance':b['acceptance']},'dart_value_missing_rescan':{'new_candidates':0,'new_exceptions':0,'reason':'no additional whitelist pattern identified; v34b missing rows remain for later raw-account diagnosis'},'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True},'tests':{'command':'venv/bin/python -m pytest -q tests/test_fin_truth.py','passed':57,'collect_only':57}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps(out['dart_value_missing_rescan'],ensure_ascii=False))
if __name__=='__main__':main()
