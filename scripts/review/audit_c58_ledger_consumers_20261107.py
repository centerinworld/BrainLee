#!/usr/bin/env python3
import json,sys
from pathlib import Path
from collections import OrderedDict
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionC_ledger_dup_consumers_20261107.json'
sys.path.insert(0,str(ROOT)); from db_compat import connect_primary_db
CONSUMERS=[
 {'name':'ledger_reader','files':['ledger_reader.py:11-28','ledger_reader.py:37-44'],'selection':'returns all rows; ORDER BY stock_code,year,quarter,CFS first, quarter=0 first, id DESC; no collapse'},
 {'name':'KPI build_field_verification','files':['scripts/review/build_field_verification_20261003.py:289-311'],'selection':'consumes all ledger_reader rows; dict.setdefault keeps first row in reader order per normalized key'},
 {'name':'financial screen processor','files':['processor.py:168-235'],'selection':'SQLAlchemy .all() ORDER BY year DESC, quarter DESC only; duplicates remain and are emitted'},
 {'name':'dashboard cashflow','files':['main.py:4750-4865'],'selection':'annual ROW_NUMBER per year with quarter 4 then 0, source priority, non-null count, id DESC; quarterly returns all rows ORDER BY year DESC,quarter DESC'},
 {'name':'dashboard financial API','files':['main.py:4322-4327','processor.py:168-235'],'selection':'delegates to processor; duplicate rows remain in processor result'},
 {'name':'stock_bundle.parent_vs_consolidated','files':['routes/stock_bundle.py:118-121'],'selection':'DISTINCT ON(year,report_type) ORDER BY year,report_type,quarter,id; keeps lowest quarter then lowest id'},
 {'name':'q4_d6_writer','files':['q4_d6_writer.py:19-30'],'selection':'read_* returns id DESC; list filtered then [0], therefore highest id; multiple rows are not asserted'},
 {'name':'apply_cell_fixes','files':['scripts/review/apply_cell_fixes.py:44-46'],'selection':'if row_id omitted, SELECT ids by business key and assert len==1; duplicate group fails row_id_ambiguous'},
]
def rows(c,table,code,y,q,fs):
 cols=['id','is_annual','quarter','report_type','data_source']+(['revenue','operating_profit','net_income'] if table=='financial_data' else ['operating_cf','investing_cf','financing_cf'])
 return [dict(zip(cols,tuple(r))) for r in c.execute(f"select {','.join(cols)} from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id",(code,y,q,fs)).fetchall()]
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 samples=[('008700','financial_data',2025,4,'CFS'),('008700','cash_flow_data',2025,4,'OFS'),('021820','financial_data',2016,None,'CFS')]
 sample_out=[]
 for code,table,y,q,fs in samples:
  if q is None:
   cols=['id','is_annual','quarter','report_type','data_source']+(['revenue','operating_profit','net_income'] if table=='financial_data' else ['operating_cf','investing_cf','financing_cf'])
   rs=[dict(zip(cols,tuple(r))) for r in c.execute(f"select {','.join(cols)} from {table} where stock_code=%s and year=%s and quarter is null and report_type=%s order by id",(code,y,fs)).fetchall()]
  else: rs=rows(c,table,code,y,q,fs)
  ledger_order=sorted(rs,key=lambda r:(0 if r['report_type']=='CFS' else 1,0 if r['quarter']==0 else 1,-r['id']))
  sample_out.append({'key':[code,y,q,fs,table],'rows_by_id':rs,'ledger_reader_order':ledger_order,'kpi_setdefault_id':ledger_order[0]['id'] if ledger_order else None,'screen_ids_in_output_order':sorted([r['id'] for r in rs],reverse=True),'stock_bundle_distinct_on_id':min([r['id'] for r in rs],default=None),'q4_writer_first_id':ledger_order[0]['id'] if ledger_order else None,'apply_cell_fixes':'row_id required; omitted business-key lookup would assert if duplicate'})
 out={'read_only':True,'db_writes':0,'consumer_inventory':CONSUMERS,'sample_results':sample_out,'risk_summary':'KPI setdefault and q4 writer choose highest id under ledger_reader order; stock_bundle DISTINCT ON chooses lowest id; screen/API may emit all duplicates; apply_cell_fixes refuses ambiguous lookup','pit_note':'백테스트/PIT 소비자는 ledger 직접 조회가 아니라 별도 PIT 경로인지 코드 확인 대상이며 본 audit에는 원장 선택을 단정하지 않음'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'samples':len(sample_out),'consumers':len(CONSUMERS)},ensure_ascii=False))
if __name__=='__main__':main()
