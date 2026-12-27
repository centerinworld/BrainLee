#!/usr/bin/env python3
import json, math, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/c1_confirmed_factor_audit_20261107.json'
def close(a,b): return a is not None and b is not None and abs(math.log(max(abs(float(a)),1e-12)/max(abs(float(b)),1e-12)))<=math.log(1.05)
def main():
 c=connect_primary_db(readonly=True,timeout=900); sample=c.execute("select p.stock_code,p.event_date,p.price_ratio,e.event_type,e.share_ratio,e.backward_price_factor,e.evidence_rcept_no from price_jump_audit p left join corporate_action_events e on e.stock_code=p.stock_code and e.event_date=p.event_date where p.classification='confirmed_corporate_action' order by random() limit 30").fetchall(); mism=[]; match=0
 for r in sample:
  code,dt,pr,et,sr,bf,rc=r; expected=(1/float(sr) if sr and et in ('stock_split','face_value_split','bonus_issue','stock_dividend') else float(bf) if bf else None); ok=close(pr,expected)
  if ok: match+=1
  else: mism.append({'stock_code':code,'event_date':str(dt),'event_type':et,'share_ratio':sr,'stored_factor':bf,'observed_price_ratio':pr,'recomputed_factor':expected,'cause':'comparison_basis_mismatch' if et in ('company_split','rights_issue','merger') else 'stored_factor_or_date_review'})
 codes=c.execute("select distinct stock_code from corporate_action_events where adjustment_status='factor_confirmed' and backward_price_factor is not null").fetchall(); nrows=c.execute("select count(*) from price_history p where exists (select 1 from corporate_action_events e where e.stock_code=p.stock_code and e.adjustment_status='factor_confirmed' and e.backward_price_factor is not null and p.date::date < e.event_date::date)").fetchone()[0]
 out={'read_only':True,'confirmed_count':c.execute("select count(*) from price_jump_audit where classification='confirmed_corporate_action'").fetchone()[0],'consumers':{'backtest_common.py:1456':'load_adjusted_prices; adjusted_prices callers','backtest_common.py:1089-1135':'factor loader','trend_rules.py:154-159':'trend signal adjustment','backtest_common.py:4552':'adjusted-loader artifact stats','routes/market_radar.py:1331-1336':'factor display/read'},'impact_scope':{'confirmed_codes':len(codes),'price_history_rows_before_confirmed_events':nrows},'sample_30':{'n':len(sample),'match':match,'mismatch':len(mism),'mismatch_rows':mism,'mismatch_causes':dict(Counter(x['cause'] for x in mism))},'full_plan':{'no_changes':True,'recompute_after_approval':'only stored-factor/date rows; regenerate adjusted prices from earliest corrected event and rerun backtests with new run_id'}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'sample_match':match,'sample_mismatch':len(mism),'price_rows_estimate':nrows},ensure_ascii=False))
if __name__=='__main__': main()
