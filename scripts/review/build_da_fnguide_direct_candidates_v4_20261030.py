#!/usr/bin/env python3
import json,sys,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.json';OUT=ROOT/'research_outputs/da_fnguide_direct_candidates_v4_20261030.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900); src=json.loads(INP.read_text()); rows=[]; held=collections.Counter()
 for x in src.get('rows',[]):
  if int(x['quarter'])!=0: continue
  table,col,code,y,fs=x['table'],x['field'],x['stock_code'],int(x['year']),x['report_type']; fg=float(x['fnguide_value']);
  dbrows=c.execute(f"select id,quarter,is_annual,{col} from {table} where stock_code=%s and year=%s and report_type=%s and quarter in (0,4) order by id",(code,y,fs)).fetchall()
  if not dbrows: held['NO_ANNUAL_ROW']+=1;continue
  group=f'{table}|{code}|{y}|{fs}|{col}'; q3cum=None
  if table=='cash_flow_data':
   q3=c.execute("select depreciation,value_type from cash_flow_data where stock_code=%s and year=%s and quarter=3 and report_type=%s order by id desc limit 1",(code,y,fs)).fetchone()
   if not q3 or q3[0] is None or q3[1] not in ('cumulative','derived_q4','cumulative→derived'): held['Q3_NOT_CUMULATIVE']+=1;continue
   q3cum=q3[0]
  for rid,q,ann,cur in dbrows:
   kind='annual' if int(q)==0 else ('annual_copy' if ann else 'derived_q4_q')
   target=col; new=fg; q3v=q3cum
   if kind=='derived_q4_q':
    if table!='cash_flow_data': held['FINANCIAL_Q4_UNSUPPORTED']+=1;continue
    target='depreciation_q'; new=fg-float(q3cum); kind='derived_q4_q'
   rows.append({'id':int(rid),'table':table,'stock_code':code,'year':y,'quarter':int(q),'is_annual':bool(ann),'report_type':fs,'field':target,'current_value':cur,'correction_value':new,'row_kind':kind,'q3_cumulative':q3v,'group_key':group,'source':'fnguide_direct'})
 result={'approval_ref':'user_approved_20261029_da_fnguide_direct','rows':rows,'groups':len({x['group_key'] for x in rows}),'held_reason_counts':dict(held),'db_writes':0,'read_only':True};OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({'groups':result['groups'],'rows':len(rows),'held_reason_counts':dict(held),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
