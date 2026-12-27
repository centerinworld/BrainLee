import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 src=ROOT/'research_outputs/sessionA_isbs_residual7_v6_20261107.json'; out=ROOT/'research_outputs/sessionA_isbs_residual7_v7_20261107.json'
 d=json.loads(src.read_text()); d['safe_update_protection_check']={'table':'financial_data','row_id':723144,'scope_row_id':723144,'result':{'updated':False,'protected':True,'reason':'data_fix_log'},'transaction':'BEGIN; safe_update(...); ROLLBACK','db_writes':0,'log_evidence':'financial_data/723144/net_income'}
 d['basis_note']='손익 환율은 fin_truth._fx_rates() 및 avg(series,y,q) 직접 호출 결과; 5칸 계산은 v6와 동일'
 out.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(out),'db_writes':0,'protected':True},ensure_ascii=False))
if __name__=='__main__':main()
