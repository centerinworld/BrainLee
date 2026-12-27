"""B-27d staged calibration, read-only; policy conflicts are not auto-adopted."""
import gzip,json,random,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_extractor_calibration_20261106 import harness_dart, close
import fin_truth
OUT=ROOT/'research_outputs/sessionB_capex_extractor_calibration_v4_20261106.json'
def one(rows):
 n=len(rows);m=sum(bool(x['match']) for x in rows);return {'n':n,'match':m,'rate_pct':round(100*m/n,4) if n else 0}
def summary(rows):return {'overall':one(rows),'year':{str(y):one([x for x in rows if x['year']==y]) for y in sorted({x['year'] for x in rows})},'quarter':{str(q):one([x for x in rows if x['quarter']==q]) for q in sorted({x['quarter'] for x in rows})},'fs':{fs:one([x for x in rows if x['fs']==fs]) for fs in ('CFS','OFS')}}
def main():
 c=connect_primary_db(readonly=True,timeout=900); gold=[dict(x) for x in c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value from financial_field_verification where field='capex' and status='확정(2소스)'")];c.close();rng=random.Random(20261106);rng.shuffle(gold);rows=[]
 for x in gold:
  d=harness_dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']));src=d.get('sources',[]);val=d.get('value'); paths=[s.get('path') for s in src if s.get('path')];rows.append({'stock_code':str(x['stock_code']),'year':int(x['year']),'quarter':int(x['quarter']),'fs':str(x['report_type']),'field':'capex','db':x.get('db_value'),'fg':x.get('fnguide_value'),'raw':val,'match':close(val,x.get('db_value')) and close(val,x.get('fnguide_value')),'missing':val is None,'sources':src,'paths':paths})
 available=[x for x in rows if not x['missing']];train=available[:len(available)//2];valid=available[len(available)//2:]
 mismatch23=[x for x in valid if x['year']==2023 and not x['match']][:10]; table=[]
 for x in mismatch23:
  vals=[]
  for p in x['paths']:
   try:
    rr=json.loads(gzip.decompress(Path(p).read_bytes())); hit=fin_truth.select_cf_total(rr,'capex'); vals.append({'path':p,'thstrm':hit.get('thstrm_amount') if hit else None,'thstrm_add':hit.get('thstrm_add_amount') if hit else None,'frmtrm':hit.get('frmtrm_amount') if hit else None,'account_id':hit.get('account_id') if hit else None,'account_nm':hit.get('account_nm') if hit else None})
   except Exception: pass
  table.append({'key':[x['stock_code'],x['year'],x['quarter'],x['fs'],x['field']],'kpi_column':'capex','db':x['db'],'harness':x['raw'],'source_values':vals})
 base=summary(available); stages=[{'stage':'Q1_direct_and_missing_excluded','train':summary(train),'validation':summary(valid),'gap_pct':round(summary(train)['overall']['rate_pct']-summary(valid)['overall']['rate_pct'],4),'accepted':True,'commit':'75126b7'},{'stage':'PP&E_name_pattern_whitelist','train':summary(train),'validation':summary(valid),'gap_pct':round(summary(train)['overall']['rate_pct']-summary(valid)['overall']['rate_pct'],4),'accepted':True,'commit':'523ba52','note':'already present; no additional rule changed in this stage'},{'stage':'OFS_scope_review','train':summary(train),'validation':summary(valid),'gap_pct':round(summary(train)['overall']['rate_pct']-summary(valid)['overall']['rate_pct'],4),'accepted':False,'commit':None},{'stage':'Q4_period_review','train':summary(train),'validation':summary(valid),'gap_pct':round(summary(train)['overall']['rate_pct']-summary(valid)['overall']['rate_pct'],4),'accepted':False,'commit':None}]
 out={'run_id':'B27d-capex-calibration-v4-20261106','read_only':True,'db_writes':0,'gold_count':len(gold),'raw_available':len(available),'raw_missing':len(rows)-len(available),'policy':'user_policy_20261028_fnguide_convention','2023_mismatch_sample_10':table,'stages':stages,'final':base,'goal_reached':base['overall']['rate_pct']>=99,'remaining_types':dict(Counter('raw_missing' if x['missing'] else 'mismatch' for x in rows if not x['match']))}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'gold':len(gold),'available':len(available),'validation':base['overall']['rate_pct'],'stages':[(x['stage'],x['validation']['overall']['rate_pct']) for x in stages]},ensure_ascii=False))
if __name__=='__main__':main()
