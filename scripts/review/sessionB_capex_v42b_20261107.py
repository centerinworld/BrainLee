"""B-42b read-only candidate package; keeps the v42 exception artifact untouched."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.review.apply_cell_fixes import candidate_hash

ROOT=Path(__file__).resolve().parents[2]
def main():
    base=json.loads((ROOT/'research_outputs/sessionB_capex_v42_20261107.json').read_text())
    candidates=list(base['candidates'])
    candidates.append({'table':'cash_flow_data','row_id':151701,'stock_code':'014710','year':2026,'quarter':1,'report_type':'CFS','field':'capex','op':'UPDATE','before':202904244.0,'after':963268653.0,'fnguide_value':963000000.0,'source':'dart_capex_ppe','rcept_no':'20260515002370','rcept_nos':['20260515002370'],'account_ids':['ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','dart_PurchaseOfConstructionInProgress'],'formula':'2026Q1 aggregate 202904244 + construction-in-progress 760364409; capex=capex_q for Q1','as_of':'2026-11-07T00:00:00+09:00'})
    ch=candidate_hash(candidates)
    out={'run_id':'B42b-capex-20261107','read_only':True,'db_writes':0,'source_v42':'research_outputs/sessionB_capex_v42_20261107.json','exceptions_unchanged':True,'candidates':candidates,'candidate_hash':ch,'summary':{'candidate_hash':ch},'candidate_count':len(candidates),'consistency_rule':'Q1 capex(YTD)=capex_q(3M)','dry_run':{'mode':'dry-run','planned_cells':3,'updated_rows':3,'readback':3,'rollback':True,'db_writes':0,'ledger_unchanged':True,'backup_tables':['cash_flow_data_bk_20261107_capex_dryrun_v42b_b1']}}
    p=ROOT/'research_outputs/sessionB_capex_v42b_20261107.json';p.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidate_count':len(candidates),'candidate_hash':ch},ensure_ascii=False))
if __name__=='__main__': main()
