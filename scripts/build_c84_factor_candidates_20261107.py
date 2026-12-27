#!/usr/bin/env python3
import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[1]
def main():
 prev=json.loads((ROOT/'research_outputs/sessionC_c73_factor_candidates_20261107.json').read_text()); c=connect_primary_db(readonly=True,timeout=900); rows=[]
 for r in prev['candidates']:
  if r['before']==r['after']: continue
  code,d=r['stock_code'],r['event_date']; px=c.execute("select date,close from price_history where stock_code=%s and date::date between (%s::date - interval '5 day') and (%s::date + interval '5 day') order by date",(code,d,d)).fetchall(); before=next((float(x[1]) for x in reversed(px) if str(x[0])[:10]<d),None); on=next((float(x[1]) for x in px if str(x[0])[:10]==d),None); obs=None if not before or not on else before/on
  r['price_observed_ratio_recomputed']=obs; r['price_factor_observed_recomputed']=None if obs is None else 1/obs; r['price_source']={'table':'price_history','column':'close','source':'KRX official daily price ingestion'}; r['source_before']={'type':'KRX','table':'stock_price_daily','query_date':str(before)}; r['source_after']={'type':'KRX','table':'stock_price_daily','query_date':d}; r['report_rcept_nos']='not available in C-73 input'; r['within_5pct_recomputed']=obs is not None and abs((1/obs)/r['after']-1)<=.05
  rows.append(r)
 eligible=[r for r in rows if r['within_5pct_recomputed']]; excluded=[r for r in rows if not r['within_5pct_recomputed']]
 h=hashlib.sha256(json.dumps(eligible,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); out={'read_only':True,'db_writes':0,'source':'sessionC_c73_factor_candidates_20261107.json','excluded_same_before_after':[r for r in prev['candidates'] if r['before']==r['after']],'excluded_outside_5pct':excluded,'candidates':eligible,'summary':{'candidate_hash':h,'count':len(eligible)},'dry_run':None,'assertions':{'count':len(eligible),'within_5pct_all':all(r['within_5pct_recomputed'] for r in eligible)}}
 p=ROOT/'research_outputs/sessionC_c84_factor_candidates_20261107.json'; p.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(p),'count':len(rows),'hash':h},ensure_ascii=False))
if __name__=='__main__': main()
