#!/usr/bin/env python3
"""D&A 직접 후보 v3: 실제 원장 ID·중복 행·Q4 D-6을 포함하는 읽기 전용 생성기."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/da_fnguide_direct_candidates_v2_20261030.json'; OUT=ROOT/'research_outputs/da_fnguide_direct_candidates_v3_20261030.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900); src=json.loads(INP.read_text()); out=[]; groups={}
 for x in src.get('rows',[]):
  table=x['table']; col=x['field']; code=x['stock_code']; y=int(x['year']); q=int(x['quarter']); fs=x['report_type'];
  if q!=0: continue
  for r in c.execute(f"select id,year,quarter,is_annual,report_type,{col} from {table} where stock_code=%s and year=%s and report_type=%s and ((quarter=0) or (quarter=4)) order by id",(code,y,fs)).fetchall():
   rid,yy,qq,ann,rt,cur=r; kind='annual' if qq==0 else ('annual_copy' if ann else 'derived_q4')
   if kind=='derived_q4':
    if table=='financial_data':
     continue  # financial_data에는 depreciation_amortization_q 컬럼이 없음
    q3=c.execute(f"select {col}_q from {table} where stock_code=%s and year=%s and quarter=3 and report_type=%s order by id desc limit 1",(code,y,fs)).fetchone(); q3v=q3[0] if q3 else None; new=(float(x['fnguide_value'])-float(q3v)) if q3v is not None else None; target=f'{col}_q'
   else: new=float(x['fnguide_value']); target=col
   if new is None: continue
   out.append({'id':int(rid),'table':table,'stock_code':code,'year':y,'quarter':int(qq),'is_annual':bool(ann),'report_type':fs,'field':target,'current_value':cur,'correction_value':new,'basis':'FnGuide annual / Q4=D-6 annual-Q3 cumulative','group_key':f'{table}|{code}|{y}|{fs}|{col}','source':'fnguide_direct'})
 groups={g['group_key'] for g in out}; result={'approval_ref':'user_approved_20261029_da_fnguide_direct','read_only':True,'db_writes':0,'groups':len(groups),'rows':out,'candidate_rows':len(out)}; OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2)); print(json.dumps({'groups':len(groups),'rows':len(out),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
