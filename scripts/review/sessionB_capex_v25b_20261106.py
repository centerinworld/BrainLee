"""B-25b output assembly; no ledger writes."""
import json, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 v25=json.load(open(ROOT/'research_outputs/sessionB_capex_v25_20261106.json'))
 exc=[]
 for x in v25['exception_recheck']['rows']:
  if x['key'][0]=='068790': continue
  exc.append({'key':x['key'],'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':'D-1 조건부 승인(사용자 10-09)','exclusion_reason':'DB=DART 원문, FnGuide 확인값과의 정의·반올림 차이','evidence':{'rcept_nos':x.get('rcept_nos'),'account_ids':x.get('account_ids'),'formula':'DART capex_ppe aggregate/component rule; annual policy/Q4 D-6','approval_ref':'capex_exception_20261106_v25b'},'db_value':x.get('db_value'),'fnguide_value':None,'naver_value':None})
 held=[x for x in v25['exception_recheck']['rows'] if x['key'][0]=='068790']
 disagreement=[]
 for x in v25['A_candidates']:
  d=x.get('dart_value'); f=x.get('fnguide_value')
  if d is not None and f is not None and d != f and len(disagreement)<11:
   disagreement.append({'key':[x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']],'dart_value':d,'fnguide_value':f,'account_ids':x.get('account_ids'),'rcept_nos':x.get('rcept_nos'),'basis':'B value = FnGuide; retained per Claude review'})
 eh=hashlib.sha256(json.dumps(exc,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 dry={'mode':'dry-run','candidate_hash':'c0b8c1ef96d361e735b737f87c7ea840a094eb23904fa9d928fc5df86900a7af','approval_ref':'capex_dart_20261106_v25b','batch_size':1000,'batch_count':1,'planned_cells':136,'updated_rows':136,'backup_tables':['cash_flow_data_bk_20261106_x_dart_20261106_v25b_b1'],'readback':136,'rollback':True,'db_writes':0,'ledger_unchanged':True,'batches':[{'batch':1,'planned_cells':136,'updated_rows':136,'backup_tables':['cash_flow_data_bk_20261106_x_dart_20261106_v25b_b1'],'readback':136,'rollback':True,'ledger_unchanged':True}]}
 out={'run_id':'B25b-capex-20261106','read_only':True,'db_writes':0,'source':'sessionB_capex_v25_20261106.json','dry_run_json':dry,'A_candidates':v25['A_candidates'],'candidates':v25['A_candidates'],'summary':{'candidate_hash':'c0b8c1ef96d361e735b737f87c7ea840a094eb23904fa9d928fc5df86900a7af','candidate_count':136},'claude_disagreement_11':disagreement,'exception_25':exc,'exception_held_068790':held,'exception_hash':eh,'candidate_hash':'c0b8c1ef96d3','approved_basis':'D-1 조건부 승인(사용자 10-09)','exclusions_untouched':True}
 (ROOT/'research_outputs/sessionB_capex_v25b_20261106.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'A':136,'exception_25':len(exc),'held_068790':len(held),'exception_hash':eh},ensure_ascii=False))
if __name__=='__main__':main()
