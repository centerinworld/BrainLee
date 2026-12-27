#!/usr/bin/env python3
import json,sys,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.json';OUT=ROOT/'research_outputs/da_fnguide_direct_candidates_v5_20261030.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900);src=json.loads(INP.read_text());rows=[];held=collections.Counter()
 for x in src.get('rows',[]):
  if int(x['quarter'])!=0:continue
  table,col,code,y,fs=x['table'],x['field'],x['stock_code'],int(x['year']),x['report_type'];fg=float(x['fnguide_value'])
  dbrows=c.execute(f"select id,quarter,is_annual,{col} from {table} where stock_code=%s and year=%s and report_type=%s and quarter in (0,4) order by id",(code,y,fs)).fetchall()
  if not dbrows:held['NO_ANNUAL_ROW']+=1;continue
  group=f'{table}|{code}|{y}|{fs}|{col}';q3cum=None;bad=None;grp=[]
  if table=='cash_flow_data':
   q3=c.execute("select depreciation,value_type from cash_flow_data where stock_code=%s and year=%s and quarter=3 and report_type=%s order by id desc limit 1",(code,y,fs)).fetchone()
   if q3 and q3[0] is not None and q3[1] in ('cumulative','cumulative→derived'):q3cum=float(q3[0])
  old_ann=[float(r[3]) for r in dbrows if int(r[1])==0 and r[3] is not None]
  def add(rid,q,ann,field,cur,new,kind):grp.append({'id':int(rid),'table':table,'stock_code':code,'year':y,'quarter':int(q),'is_annual':bool(ann),'report_type':fs,'field':field,'current_value':cur,'correction_value':new,'row_kind':kind,'q3_cumulative':q3cum,'group_key':group,'source':'fnguide_direct'})
  for rid,q,ann,cur in dbrows:
   if int(q)==0:add(rid,q,ann,col,cur,fg,'annual');continue
   if ann:add(rid,q,ann,col,cur,fg,'annual_copy');continue
   if table!='cash_flow_data':
    if cur is not None:bad='FINANCIAL_Q4_NONNULL'
    continue
   if q3cum is None:bad='Q3_NOT_CUMULATIVE';break
   qv=c.execute('select depreciation_q from cash_flow_data where id=%s',(rid,)).fetchone()[0];newq=fg-q3cum
   add(rid,q,ann,'depreciation_q',qv,newq,'derived_q4_q')
   if cur is None:continue
   if old_ann and abs(float(cur)-old_ann[0])<=2e6:add(rid,q,ann,'depreciation',cur,fg,'derived_q4_cum')
   elif qv is not None and abs(float(cur)-float(qv))<=2e6:add(rid,q,ann,'depreciation',cur,newq,'derived_q4_q')
   else:bad='Q4_MAIN_AMBIGUOUS';break
  if bad:held[bad]+=1;continue
  rows+=grp
 result={'approval_ref':'user_approved_20261029_da_fnguide_direct','rows':rows,'groups':len({x['group_key'] for x in rows}),'held_reason_counts':dict(held),'db_writes':0,'read_only':True};OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({'groups':result['groups'],'rows':len(rows),'held_reason_counts':dict(held),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
