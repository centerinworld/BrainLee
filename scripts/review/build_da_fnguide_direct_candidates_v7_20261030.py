#!/usr/bin/env python3
import json,sys,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.json';OUT=ROOT/'research_outputs/da_fnguide_direct_candidates_v7_20261030.json';TOL=2_000_000
def main():
 c=connect_primary_db(readonly=True,timeout=900);src=json.loads(INP.read_text());rows=[];groups={};held=collections.Counter()
 for x in src.get('rows',[]):
  if x['quarter']!=0 or x['table']!='cash_flow_data':continue
  code,y,fs=x['stock_code'],int(x['year']),x['report_type'];g=f'cash_flow_data|{code}|{y}|{fs}|depreciation'
  q3=c.execute("select depreciation,value_type,depreciation_q from cash_flow_data where stock_code=%s and year=%s and quarter=3 and report_type=%s order by id desc limit 1",(code,y,fs)).fetchone(); qrows=c.execute("select quarter,depreciation_q from cash_flow_data where stock_code=%s and year=%s and report_type=%s and quarter in (1,2,3) order by quarter,id desc",(code,y,fs)).fetchall(); latest={};[latest.setdefault(r[0],r[1]) for r in qrows]
  r1=bool(q3 and q3[0] is not None and q3[1] is None and all(i in latest and latest[i] is not None for i in (1,2,3)) and abs(float(q3[0])-sum(float(latest[i]) for i in (1,2,3)))<=TOL)
  q3cum=float(q3[0]) if q3 and q3[0] is not None and (q3[1] in ('cumulative','cumulative→derived') or r1) else None
  if q3cum is None: continue
  fg=float(x['fnguide_value']); db=c.execute("select id,quarter,is_annual,depreciation,depreciation_q from cash_flow_data where stock_code=%s and year=%s and report_type=%s and quarter in (0,4) order by id",(code,y,fs)).fetchall(); ann=[r for r in db if r[1]==0 and r[3] is not None]
  if not ann:held['NO_ANNUAL_ROW']+=1;continue
  r2=any(r[1]==4 and not r[2] and r[3] is not None and r[4] is not None and abs(float(r[3])-float(ann[0][3]))>TOL and abs(float(r[3])-float(r[4]))>TOL for r in db)
  if not r1 and not r2:continue
  rule='R1' if r1 else 'R2'; grp=[]
  for rid,q,ia,cur,curq in db:
   if q==0: target='depreciation';new=fg;kind='annual'
   elif ia: target='depreciation';new=fg;kind='annual_copy'
   else:
    target='depreciation_q';new=fg-q3cum;kind='derived_q4_q';grp.append({'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':4,'is_annual':False,'report_type':fs,'field':'depreciation_q','current_value':curq,'correction_value':new,'row_kind':kind,'rescue_rule':rule,'q3_cumulative':q3cum,'group_key':g,'source':'fnguide_direct_'+rule});
    if rule=='R1' and cur is not None: target='depreciation';new=fg;kind='derived_q4_cum'
    else: continue
   grp.append({'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':int(q),'is_annual':bool(ia),'report_type':fs,'field':target,'current_value':cur,'correction_value':new,'row_kind':kind,'rescue_rule':rule,'q3_cumulative':q3cum,'group_key':g,'source':'fnguide_direct_'+rule})
  groups[g]=grp
 rows=[z for v in groups.values() for z in v];result={'approval_ref':'user_approved_20261029_da_fnguide_direct','rows':rows,'groups':len(groups),'held_reason_counts':dict(held),'by_rule':dict(collections.Counter(x['rescue_rule'] for x in rows)),'db_writes':0,'read_only':True};OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({'groups':len(groups),'rows':len(rows),'by_rule':result['by_rule'],'held_reason_counts':dict(held),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
