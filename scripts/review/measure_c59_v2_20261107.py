#!/usr/bin/env python3
import json,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionC_kpi_vs_screen_rows_20261107.json';sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
FIN=['revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity']; CF=['operating_cf','investing_cf','financing_cf','capex']
def main():
 audit=json.loads((ROOT/'research_outputs/ledger_duplicate_audit_20261107.json').read_text()); c=connect_primary_db(readonly=True,timeout=900); ex={(str(r[0]),int(r[1]),r[2],r[3] or 'CFS',r[4]) for r in c.execute('select stock_code,year,quarter,report_type,field from financial_field_exception').fetchall()}
 mism=Counter(); suspicious=[]; samples=[]; details=[]; spec=[('financial_data',audit['financial_data']['groups'],FIN),('cash_flow_data',audit['cash_flow_data']['groups'],CF)]
 for table,groups,fields in spec:
  for g in groups:
   k=g['key']; code=str(k['stock_code']); y=int(k['year']); q=k.get('quarter'); fs=k.get('report_type') or 'CFS'; rs=g['rows'];
   # audit rows carry [values] in the canonical field order.
   order=FIN if table=='financial_data' else ['operating_cf','investing_cf','financing_cf']
   def rank(r): return (0 if r.get('report_type')=='CFS' else 1,0 if r.get('is_annual') and r.get('quarter')==0 else 1,-int(r['id']))
   # missing is_annual is inferred from rows' explicit values; dashboard KPI order uses quarter first then id.
   kpi=min(rs,key=lambda r:(0 if str(r.get('data_source','')).startswith('') else 1,0 if r.get('is_annual') and r.get('quarter')==0 else 1,-int(r['id'])))
   screen=min(rs,key=lambda r:((r.get('quarter') if r.get('quarter') is not None else 999),int(r['id'])))
   diffs={}
   for i,f in enumerate(order):
    a=kpi['values'][i] if i<len(kpi['values']) else None; b=screen['values'][i] if i<len(screen['values']) else None
    if a!=b and not (a is None and b is None):
     status='exception' if (code,y,q,fs,f) in ex else 'status_unresolved'
     mism[(table,f,status)]+=1; diffs[f]={'kpi':a,'screen':b,'status':status}
   if diffs:
    d={'key':[code,y,q,fs,table],'kpi_id':kpi['id'],'screen_id':screen['id'],'field_diffs':diffs}
    details.append(d)
    if (code,y,q,fs) in {('008700',2025,4,'CFS'),('008700',2025,4,'OFS'),('021820',2016,None,'CFS')}: samples.append(d)
 out={'read_only':True,'db_writes':0,'source_audit':'research_outputs/ledger_duplicate_audit_20261107.json','duplicate_group_count':audit['financial_data']['duplicate_group_count']+audit['cash_flow_data']['duplicate_group_count'],'mismatch_counts':{f'{a}:{b}:{d}':v for (a,b,d),v in mism.items()},'suspicious_confirmed_screen_rows':suspicious,'sample_results':samples,'all_mismatch_details':details,'status_note':'중복 감사 산출물에는 KPI 상태별 값이 없어 상태 없는 중복은 status_unresolved로 보수 집계했다. financial_field_exception 등록은 exception으로 구분했다.','api_rule':'cash_flow annual ROW_NUMBER priority quarter4→0, source dart, non-null count, id DESC; quarterly returns all rows (복수)'}
 assert len(samples)>=1; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'duplicate_groups':out['duplicate_group_count'],'mismatch_cells':sum(mism.values())},ensure_ascii=False))
if __name__=='__main__':main()
