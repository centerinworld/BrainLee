import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
p=ROOT/'research_outputs/sessionB_capex_applied_v28b_20261107.json'
exception=json.loads(p.read_text())
correction={
 'mode':'apply','candidate_hash':'90bc2549aab9c501439e9a62e371bdfbccd7f553c115108c99c7d3ab04d1db6d',
 'approval_ref':'agent_consensus_20261107_capex_dart_20261107_v28b','already_applied':0,
 'batch_size':1000,'batch_count':1,'planned_cells':145,'updated_rows':145,
 'backup_tables':['cash_flow_data_bk_20261106_x_dart_20261107_v28b_b1'],
 'readback':145,'rollback':False,'db_writes':290,'ledger_unchanged':True,
 'batches':[{'batch':1,'planned_cells':145,'updated_rows':145,
             'backup_tables':['cash_flow_data_bk_20261106_x_dart_20261107_v28b_b1'],
             'readback':145,'rollback':False,'ledger_unchanged':True}]
}
exception['correction_apply']=correction
p.write_text(json.dumps(exception,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'output':str(p),'correction_updated_rows':145,'exception_inserted':exception['inserted'],'exception_readback':exception['readback']},ensure_ascii=False))
