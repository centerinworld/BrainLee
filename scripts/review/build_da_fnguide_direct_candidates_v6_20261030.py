#!/usr/bin/env python3
import json,sys,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.json';OUT=ROOT/'research_outputs/da_fnguide_direct_candidates_v6_20261030.json';TOL=2_000_000
def main():
 c=connect_primary_db(readonly=True,timeout=900);src=json.loads(INP.read_text());rows=[];st=collections.Counter();seen=set()
 for x in src.get('rows',[]):
  if x['quarter']!=0 or x['table']!='cash_flow_data':continue
  code,y,fs=x['stock_code'],int(x['year']),x['report_type'];g=f'cash_flow_data|{code}|{y}|{fs}|depreciation'
  if g in seen:continue
  q3=c.execute("select id,depreciation,value_type,depreciation_q from cash_flow_data where stock_code=%s and year=%s and quarter=3 and report_type=%s order by id desc limit 1",(code,y,fs)).fetchone();
  if not q3 or q3[1] is None: st['Q3_NULL_OR_MISSING']+=1;continue
  qrows=c.execute("select quarter,depreciation_q from cash_flow_data where stock_code=%s and year=%s and report_type=%s and quarter in (1,2,3) order by quarter,id desc",(code,y,fs)).fetchall(); latest={};[latest.setdefault(r[0],r[1]) for r in qrows]
  q3cum=float(q3[1]) if q3[2] in ('cumulative','cumulative→derived') else None
  if q3cum is None and all(i in latest and latest[i] is not None for i in (1,2,3)) and abs(float(q3[1])-sum(float(latest[i]) for i in (1,2,3)))<=TOL:q3cum=float(q3[1]);st['R1_rescued']+=1
  if q3cum is None:st['Q3_NOT_CUMULATIVE']+=1;continue
  fg=float(x['fnguide_value']); dbrows=c.execute("select id,quarter,is_annual,depreciation,depreciation_q from cash_flow_data where stock_code=%s and year=%s and report_type=%s and quarter in (0,4) order by id",(code,y,fs)).fetchall(); ann=[r for r in dbrows if r[1]==0 and r[3] is not None]
  if not ann:continue
  for rid,q,ia,cur,curq in dbrows:
   if q!=4 or ia:continue
   if cur is None or curq is None:continue
   if abs(float(cur)-float(ann[0][3]))<=TOL or abs(float(cur)-float(curq))<=TOL:continue
   rows += [{'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':4,'is_annual':False,'report_type':fs,'field':'depreciation','current_value':cur,'correction_value':fg,'row_kind':'derived_q4_cum','q3_cumulative':q3cum,'group_key':g,'source':'fnguide_direct_R2'}, {'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':4,'is_annual':False,'report_type':fs,'field':'depreciation_q','current_value':curq,'correction_value':fg-q3cum,'row_kind':'derived_q4_q','q3_cumulative':q3cum,'group_key':g,'source':'fnguide_direct_R2'}];st['R2_rescued']+=1;seen.add(g)
 result={'approval_ref':'user_approved_20261029_da_fnguide_direct','rows':rows,'groups':len({x['group_key'] for x in rows}),'counts':dict(st),'db_writes':0,'read_only':True};OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({'groups':result['groups'],'rows':len(rows),'counts':dict(st),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
