"""B-27c staged, read-only CapEx calibration diagnostics."""
import json, random, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_extractor_calibration_20261106 import harness_dart, close
OUT=ROOT/'research_outputs/sessionB_capex_extractor_calibration_v3_20261106.json'
def stats(rows):
 def one(z):
  n=len(z);m=sum(bool(r['match']) for r in z);return {'n':n,'match':m,'rate_pct':round(100*m/n,4) if n else 0}
 return {'n':len(rows),'match':sum(bool(r['match']) for r in rows),'rate_pct':round(100*sum(bool(r['match']) for r in rows)/len(rows),4) if rows else 0,'year':{str(y):one([r for r in rows if r['year']==y]) for y in sorted({r['year'] for r in rows})},'quarter':{str(q):one([r for r in rows if r['quarter']==q]) for q in sorted({r['quarter'] for r in rows})},'fs':{fs:one([r for r in rows if r['fs']==fs]) for fs in ('CFS','OFS')}}
def main():
 c=connect_primary_db(readonly=True,timeout=900); gold=[dict(r) for r in c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value from financial_field_verification where field='capex' and status='확정(2소스)'")];c.close();rng=random.Random(20261106);rng.shuffle(gold); rows=[]
 for x in gold:
  d=harness_dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])); val=d.get('value');src=d.get('sources',[]);paths=[s.get('path') for s in src if s.get('path')]; rows.append({'stock_code':str(x['stock_code']),'year':int(x['year']),'quarter':int(x['quarter']),'fs':str(x['report_type']),'db':x.get('db_value'),'fg':x.get('fnguide_value'),'raw':val,'match':close(val,x.get('db_value')) and close(val,x.get('fnguide_value')),'missing_reason':d.get('missing_reason'),'paths':paths,'sources':src})
 available=[r for r in rows if r['raw'] is not None]; tuning=available[:len(available)//2];validation=available[len(available)//2:]
 y23=[r for r in rows if r['year']==2023 and r['raw'] is not None]; sample=rng.sample(y23,min(10,len(y23)))
 account_freq=Counter()
 for r in tuning:
  if not r['match']:
   for s in r['sources']:
    rr=s.get('row') if isinstance(s,dict) else None
    if rr: account_freq[(rr.get('account_id'),rr.get('account_nm'))]+=1
 stages=[{'stage':'baseline_Q1_direct_raw_available_denominator','rule':'Q1 thstrm_amount direct; raw-missing excluded from denominator','training':stats(tuning),'validation':stats(validation),'train_validation_gap_pct':round(stats(tuning)['rate_pct']-stats(validation)['rate_pct'],4),'accepted_rule_change':False}]
 out={'run_id':'B27c-capex-calibration-v3-20261106','read_only':True,'db_writes':0,'gold_count':len(gold),'raw_available':len(available),'raw_missing':len(rows)-len(available),'stages':stages,'account_frequency_training_mismatches':[{'account_id':k[0],'account_nm':k[1],'count':v} for k,v in account_freq.most_common(30)],'2023_sample_10':sample,'ofs_sample_10':[r for r in available if r['fs']=='OFS'][:10],'q4_sample_10':[r for r in available if r['quarter']==4][:10],'policy_check':{'2023_Q1_Q3':'thstrm_amount direct','2023_annual':'next-year frmtrm fallback thstrm','Q4':'annual minus Q3 YTD D-6'},'goal_reached':stats(validation)['rate_pct']>=99,'next_action':'continue tuning only on training half; no ledger write'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'gold':len(gold),'available':len(available),'missing':len(rows)-len(available),'validation_rate':stats(validation)['rate_pct'],'gap':stages[0]['train_validation_gap_pct']},ensure_ascii=False))
if __name__=='__main__':main()
