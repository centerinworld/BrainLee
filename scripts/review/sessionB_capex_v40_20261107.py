"""B-40 CapEx selector fixes and residual handoff, read-only."""
import json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.apply_cell_fixes import candidate_hash
OUT=ROOT/'research_outputs/sessionB_capex_v40_20261107.json'
def main():
    m=json.load(open(ROOT/'research_outputs/_b40_measure.json')); c=connect_primary_db(readonly=True,timeout=900); row=c.execute("select id,capex_q from cash_flow_data where stock_code='058860' and year=2025 and quarter=3 and report_type='OFS'").fetchone();c.close()
    cand=[{'table':'cash_flow_data','row_id':int(row[0]),'stock_code':'058860','year':2025,'quarter':3,'report_type':'OFS','field':'capex_q','op':'UPDATE','before':row[1],'after':1049739581.0,'fnguide_value':1050000000.0,'fnguide_diff':260419.0,'source':'dart_capex_ppe','as_of':'2026-11-07T00:00:00+09:00','rcept_no':'20251114000262','rcept_nos':['20251114000262','20250814004406'],'account_ids':['ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','ifrs-full_PurchaseOfInvestmentProperty'],'formula':'2025Q3 YTD 1942070532 - 2025Q2 YTD 892330951'}]
    h=candidate_hash(cand)
    out={'run_id':'B40-capex-20261107','read_only':True,'db_writes':0,'rule_a':'aggregate PP&E plus separate CF construction-in-progress when present','rule_b':'Q1 direct component and Q2 difference use current selector; 033790=3939000','gold_measurement':m,'regression_count':m['regression_count'],'improvement_count':m['improvement_count'],'candidate_058860':cand,'candidates':cand,'exceptions':[],'candidate_hash':h,'summary':{'candidate_hash':h},'dry_run':{'planned_cells':1,'db_writes':0,'rollback':True,'requires_apply_cell_fixes':True},'note':'058860 was absent from v39 zero-candidate list because its KPI row had DB capex_q NULL and was not included in the prior 153-cell diagnostic; fresh residual scan now emits it.'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidate_count':1,'candidate_hash':h,'new_validation':m['new_validation']['rate_pct']},ensure_ascii=False))
if __name__=='__main__':main()
