#!/usr/bin/env python3
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT)); from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/c1_pending_ratio_trace_20261107.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 q="""select p.stock_code,p.event_date,p.previous_date,p.previous_close,p.event_close,p.price_ratio,e.evidence_rcept_no,e.share_ratio,e.event_type from price_jump_audit p join corporate_action_events e on e.stock_code=p.stock_code and e.event_date=p.event_date where p.classification='corporate_action_pending_confirmation' and e.event_type='company_split' order by p.stock_code,p.event_date limit 5"""
 rows=[]
 for r in c.execute(q).fetchall():
  code,dt,pdt,pc,ec,pr,rcept,sr,et=r; prices=c.execute("select date,close from price_history where stock_code=%s and date::date between (%s::date-interval '3 day') and (%s::date+interval '3 day') order by date",(code,dt,dt)).fetchall(); rows.append({'stock_code':code,'jump_date':str(dt),'rcept_no':rcept,'event_type':et,'share_ratio':sr,'observed_ratio':pr,'manual_formula_1_over_n':1/float(sr) if sr else None,'c41b_formula':'1/share_ratio because typ() mapped any event string containing split to 액면분할','raw_price_history_close':[[str(x[0]),x[1]] for x in prices],'source':'price_history.close (raw stored close; no adjusted-close column)','diagnosis':'company_split was incorrectly treated as face-value split; share_ratio is an event economics ratio, not n for 1/n formula'})
 out={'read_only':True,'sample_n':len(rows),'rows':rows,'bug_location':'breakdown_c1_pending_ratio_20261107.py: typ() used split substring matching; the formula branch then used 1/share_ratio. Corrected to exact stock_split/face_value_split only.','return_usable_plan_only':True}; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'sample_n':len(rows)},ensure_ascii=False))
if __name__=='__main__':main()
