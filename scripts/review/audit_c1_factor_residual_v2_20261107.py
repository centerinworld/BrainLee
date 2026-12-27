#!/usr/bin/env python3
import json,math,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/c1_factor_residual_audit_v2_20261107.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900);q="""select p.stock_code,p.event_date,p.previous_date,p.price_ratio,e.event_type,e.backward_price_factor,s.market from price_jump_audit p join lateral (select * from corporate_action_events e0 where e0.stock_code=p.stock_code and e0.event_date=p.event_date and e0.adjustment_status='factor_confirmed' and e0.backward_price_factor is not null order by (case when upper(coalesce(e0.source,'')) like 'DART%' then 0 else 1 end),coalesce(e0.confidence,0) desc,e0.id desc limit 1)e on true left join lateral(select market from stock_universe u where u.stock_code=p.stock_code limit 1)s on true where p.classification='confirmed_corporate_action' order by p.stock_code,p.event_date""";rows=[]
 for code,dt,pdt,pr,et,f,market in c.execute(q).fetchall():
  idx='^KS11' if market=='KOSPI' else '^KQ11' if market=='KOSDAQ' else None;ir=None
  if idx:
   a=c.execute("select close from price_history where stock_code=%s and date::date=%s",(idx,pdt)).fetchone();b=c.execute("select close from price_history where stock_code=%s and date::date=%s",(idx,dt)).fetchone();ir=float(b[0])/float(a[0]) if a and b and a[0] and b[0] else None
  if not f or not ir:cl='price_gap';res=None
  else:res=(float(pr)/float(f))/ir;dev=abs(math.log(res));cl='factor_ok' if dev<=math.log(1.05) else ('factor_suspect' if dev<=math.log(1.30) else 'factor_wrong')
  rows.append({'stock_code':code,'event_date':str(dt),'event_type':et,'market':market,'observed_ratio':pr,'index_change':ir,'stored_factor':f,'residual':res,'classification':cl})
 counts=Counter(x['classification'] for x in rows);assert sum(counts.values())==len(rows);wrong=[x for x in rows if x['classification']=='factor_wrong'];by=Counter(x['event_type'] or 'unknown' for x in wrong);codes=set(x['stock_code'] for x in wrong);ph=','.join('%s' for _ in codes) or "''";n=c.execute(f"select count(*) from price_history where stock_code in ({ph})",tuple(codes)).fetchone()[0] if codes else 0;since=c.execute(f"select count(distinct stock_code) from price_history where stock_code in ({ph}) and date::date>='2016-01-01'",tuple(codes)).fetchone()[0] if codes else 0;doc={'read_only':True,'input_rows':len(rows),'dedup_rule':'same stock/date: DART source, confidence desc, id desc','counts':dict(counts),'factor_wrong_by_type':dict(by),'factor_wrong_sample':wrong[:10],'factor_wrong_codes':sorted(codes),'factor_wrong_price_history_rows':n,'factor_wrong_codes_since_2016':since,'index_source':'price_history.close only: ^KS11 KOSPI, ^KQ11 KOSDAQ','signal_overlap':{'current_snapshot_checked':False,'plan':'join wrong codes to current active signals and virtual holdings'},'rows':rows,'correction_plan':'approval only: repair factor, regenerate adjusted prices from event date, rerun impacted backtests with new run_id'};OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2,default=str));print(json.dumps({'output':str(OUT),'counts':dict(counts),'wrong':len(wrong),'price_rows':n},ensure_ascii=False))
if __name__=='__main__':main()
