#!/usr/bin/env python3
import json,math,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/c1_factor_residual_audit_20261107.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900); rows=c.execute("select p.stock_code,p.event_date,p.previous_date,p.previous_close,p.event_close,p.price_ratio,e.event_type,e.backward_price_factor from price_jump_audit p join corporate_action_events e on e.stock_code=p.stock_code and e.event_date=p.event_date where p.classification='confirmed_corporate_action' and e.adjustment_status='factor_confirmed' and e.backward_price_factor is not null order by p.stock_code,p.event_date").fetchall(); out=[]
 for code,dt,pdt,pc,ec,pr,et,f in rows:
  if not pc or not ec or not f or f<=0:cl='price_gap';res=None
  else:
   res=float(pr)/float(f); dev=abs(math.log(res)); cl='factor_ok' if dev<=math.log(1.05) else ('factor_suspect' if dev<=math.log(1.30) else 'factor_wrong')
  out.append({'stock_code':code,'event_date':str(dt),'event_type':et,'observed_ratio':pr,'stored_factor':f,'residual':res,'index_change':None,'classification':cl,'index_note':'No KOSPI/KOSDAQ daily index table was available; pre-index residual only.'})
 counts=Counter(x['classification'] for x in out);assert sum(counts.values())==len(out);wrong=[x for x in out if x['classification']=='factor_wrong'];by=Counter(x['event_type'] or 'unknown' for x in wrong);codes=set(x['stock_code'] for x in wrong);ph=','.join('%s' for _ in codes) or "''";price=c.execute(f"select count(*) from price_history where stock_code in ({ph})",tuple(codes)).fetchone()[0] if codes else 0
 doc={'read_only':True,'input_rows':len(out),'counts':dict(counts),'factor_wrong_by_type':dict(by),'factor_wrong_sample':wrong[:10],'factor_wrong_codes':sorted(codes),'factor_wrong_price_history_rows':price,'signal_overlap':{'active_signal_table_checked':False,'reason':'no mutation; run-specific signal/holding snapshot required','plan':'join wrong codes to active signals and virtual holdings as-of audit timestamp'},'index_source_status':'missing from information_schema; index_change null','rows':out,'correction_plan':'approval only: validate factor direction and index-adjusted residual, repair factors, regenerate adjusted prices from affected event, rerun impacted backtests with new run_id'};OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'counts':dict(counts),'wrong':len(wrong),'price_rows':price},ensure_ascii=False))
if __name__=='__main__':main()
