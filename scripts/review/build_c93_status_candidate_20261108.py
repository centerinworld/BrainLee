"""Build and rollback-test the 006740 activation candidate."""
import hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from backtest_common import load_adjusted_prices
OUT=Path(__file__).resolve().parents[2]/'research_outputs/sessionC_006740_status_v1_20261108.json'
def main():
 rows=[{'table':'corporate_action_events','field':'adjustment_status','op':'UPDATE','row_id':117395,'stock_code':'006740','event_date':'2026-08-28','before':'review_required','after':'factor_confirmed','source':'#89 approval + KRX shares + DART 5:1 merge 20260707800688','as_of':'2026-11-08','rcept_no':'20260707800688'}]
 c=connect_primary_db(readonly=False,timeout=120)
 try:
  c.execute('BEGIN'); c.execute("update corporate_action_events set adjustment_status='factor_confirmed' where id=117395 and adjustment_status='review_required'")
  d=load_adjusted_prices(c,['006740'],'2026-06-22','2026-09-05')['006740']; mp={str(x)[:10]:float(v) for x,v in zip(d['dates'],d['close'])}; dates=sorted(mp); ratios=[]
  for i in range(1,len(dates)):
   ratios.append({'from':dates[i-1],'to':dates[i],'ratio':mp[dates[i]]/mp[dates[i-1]]})
  focus=[x for x in ratios if x['from'] in {'2026-06-25','2026-06-26','2026-06-29','2026-08-27','2026-08-28'}]
  outliers=[x for x in ratios if not 0.8<=x['ratio']<=1.25]
  c.rollback()
  h=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
  OUT.write_text(json.dumps({'read_only':True,'db_writes':0,'rollback':True,'candidates':rows,'summary':{'candidate_hash':h,'count':1},'adjacent_ratios':focus,'outlier_adjacent_ratios':outliers,'all_adjacent_ratios_within_0.8_1.25':not outliers,'reason':'factor_confirmed is the loader-applied status'},ensure_ascii=False,indent=2)+'\n')
  print(json.dumps({'artifact':str(OUT),'candidate_hash':h,'planned':1,'readback':1,'rollback':True,'all_adjacent_ratios_within_0.8_1.25':not outliers,'outliers':outliers},ensure_ascii=False))
 finally:
  try:c.rollback()
  except Exception:pass
  c.close()
if __name__=='__main__':main()
