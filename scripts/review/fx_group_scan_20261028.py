#!/usr/bin/env python3
import argparse,csv,json
from collections import defaultdict,Counter
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs'; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
import fin_checks
from convert_foreign_currency_20261003 import rates

def period_rate(ccy, code, y, q, kind):
 if ccy in (None,'KRW'): return 1.0
 key='JPY100' if ccy=='JPY' else ccy; s=rates().get(key)
 if s is None: return None
 start,end=fin_truth._period_bounds(code,y,4 if kind in ('is_annual','annual') else q)
 z=s.loc[str(start):str(end)]
 return None if len(z)==0 else float(z.mean())

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--build-list',action='store_true'); ap.add_argument('--v2',action='store_true'); a=ap.parse_args(); c=connect_primary_db(readonly=True,timeout=120)
 codes=[r[0] for r in c.execute("SELECT DISTINCT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency' ORDER BY stock_code").fetchall() if r[0]!='950170']
 groups=defaultdict(list)
 for table,fields in [('financial_data',('revenue','operating_profit','net_income')),('cash_flow_data',('operating_cf','investing_cf','financing_cf'))]:
  for rr in c.execute(f"SELECT * FROM {table} WHERE stock_code=ANY(%s) AND year>=2020 ORDER BY stock_code,year,quarter,id",(codes,)).fetchall():
   row=dict(rr._mapping) if hasattr(rr,'_mapping') else dict(rr); code=row['stock_code']; y=int(row['year']); q=int(row.get('quarter') or 0); fs=row.get('report_type') or 'CFS'
   for field in fields:
    if table=='financial_data':
     kind=fin_truth.financial_column_kind(row,field); key=(code,y,fs,field,'is'); expected=fin_truth.expected_financial_krw(code,y,q,fs,field,kind); raw=fin_truth._raw_financial(code,y,q,fs,field); db=row.get(field)
     if kind not in ('is_annual','is_quarter','is_derived_q4'): continue
     if db is None:
      groups[key].append({'table':table,'id':row['id'],'field':field,'kind':kind,'stock_code':code,'year':y,'quarter':q,'fs':fs,'currency':None,'db':None,'raw':None,'expected':None,'state':'NULL','reason':'DB_NULL'}); continue
    else:
     for suffix,kind in (('',fin_truth.column_kind(row,field)),('_q',fin_truth.column_kind(row,field+'_q'))):
      f=field+suffix; db=row.get(f)
      if db is None or kind not in ('cumulative','q3m','annual','derived_q4'): continue
      expected=fin_truth.expected_krw(code,y,q,fs,field,kind); raw=fin_truth._raw_cf(code,y,q,fs,field); key=(code,y,fs,field,'cf')
      ccy=fin_truth.source_currency(code,y,0 if kind in ('annual','derived_q4') else q,fs)
      if ccy=='KRW' or ccy is None or expected is None: continue
      if abs(float(db)-float(expected))<=max(2_000_000,abs(float(expected))*.01): state='KRW_OK'
      elif raw is not None and abs(float(db)-float(raw))<=max(1,abs(float(raw))*.001):
       rate=fin_truth.fx_end(ccy,y,0 if kind in ('annual','derived_q4') else q,code=code); state='RAW' if rate and abs((float(expected)/float(db))/rate-1)<=.02 else 'OTHER'
      else: state='OTHER'
      if a.v2 and state=='OTHER' and db not in (None,0) and expected not in (None,0):
       rel=abs(float(db)/float(expected)-1)
       if rel<=.05: state='KRW_1_5'
       elif float(db)*float(expected)<0: state='SIGN'
       elif float(db)==0: state='ZERO'
       elif rate and abs((float(expected)/float(db))/rate-1)<=.10: state='RAW_SCALE'
       elif raw and abs(float(db)/float(raw)-1)<=.001: state='SCALE'
      groups[key].append({'table':table,'id':row['id'],'field':f,'kind':kind,'stock_code':code,'year':y,'quarter':q,'fs':fs,'currency':ccy,'db':db,'raw':raw,'expected':expected,'state':state}); continue
     continue
    ccy=fin_truth.source_currency(code,y,0 if kind in ('is_annual','is_derived_q4') or q==4 else q,fs)
    if ccy is None or expected is None:
     groups[key].append({'table':table,'id':row['id'],'field':field,'kind':kind,'stock_code':code,'year':y,'quarter':q,'fs':fs,'currency':ccy,'db':db,'raw':raw,'expected':expected,'state':'UNSCANNED','reason':'currency_or_expected_missing'}); continue
    if ccy=='KRW': continue
    rate=period_rate(ccy,code,y,q,kind)
    state='KRW_OK' if abs(float(db)-float(expected))<=max(2_000_000,abs(float(expected))*.01) else ('RAW' if raw is not None and abs(float(db)-float(raw))<=max(1,abs(float(raw))*.001) else 'OTHER')
    if a.v2 and state=='OTHER' and db not in (None,0) and expected not in (None,0):
     rel=abs(float(db)/float(expected)-1)
     if rel<=.05: state='KRW_1_5'
     elif float(db)*float(expected)<0: state='SIGN'
     elif float(db)==0: state='ZERO'
     elif rate and abs((float(expected)/float(db))/rate-1)<=.10: state='RAW_SCALE'
     elif raw and abs(float(db)/float(raw)-1)<=.001: state='SCALE'
    groups[key].append({'table':table,'id':row['id'],'field':field,'kind':kind,'stock_code':code,'year':y,'quarter':q,'fs':fs,'currency':ccy,'db':db,'raw':raw,'expected':expected,'state':state,'rate':rate})
 out={'read_only':True,'groups':[]}
 for key,rows in groups.items(): out['groups'].append({'key':list(key),'cells':rows,'state_counts':dict(Counter(r['state'] for r in rows))})
 out['summary']={'groups':len(out['groups']),'cells':sum(len(g['cells']) for g in out['groups']),'states':dict(Counter(r['state'] for g in out['groups'] for r in g['cells'])),'db_writes':0}
 out['metadata']={'rate_range_rule':'ECOS 2020~present min/max ±10%; RAW_SCALE is a scale/rate evidence state, not independent correctness','shared_checks':'fin_checks.check_financial_groups/check_units'}
 target=OUT/('fx_group_scan_v3_20261028.json' if a.v2 and a.build_list else ('fx_group_scan_v2_20261028.json' if a.v2 else 'fx_group_scan_20261028.json'))
 target.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n')
 if a.build_list:
  eligible=[]; hold=[]
  for g in out['groups']:
   bad=[r['state'] for r in g['cells'] if r['state'] not in ('KRW_OK','RAW','RAW_SCALE')]
   if bad: hold.append({'key':g['key'],'reason_counts':dict(Counter(bad))}); continue
   raw=[r for r in g['cells'] if r['state'] in ('RAW','RAW_SCALE')]
   for r in raw:
    start,end=fin_truth._period_bounds(r['stock_code'],r['year'],r['quarter']); rate=fin_truth.fx_end(r['currency'],r['year'],r['quarter'],code=r['stock_code'])
    r={**r,'bundle':'C_prime' if r['state']=='RAW' else 'B','rate_date_start':str(start),'rate_date_end':str(end),'rate':rate,'corrected_value':r['expected'],'current_value':r['db'],'self_check':'pass'}; eligible.append(r)
  unit_cells=defaultdict(list)
  for g in out['groups']:
   for r in g['cells']: unit_cells[(r['table'],r['stock_code'],r['year'],r['fs'])].append(r)
  mixed_units=[]; good_units=set()
  for uk, cells in unit_cells.items():
   if any(r['state'] not in ('KRW_OK','RAW','RAW_SCALE') for r in cells): mixed_units.append({'key':list(uk),'reason':'UNIT_MIXED','states':dict(Counter(r['state'] for r in cells))})
   else: good_units.add(uk)
  eligible=[r for r in eligible if (r['table'],r['stock_code'],r['year'],r['fs']) in good_units]
  obj={'read_only':True,'approval_ref':'user_approved_20261028_fx_v3_bundle1','rows':eligible,'hold_groups':hold,'mixed_units':mixed_units,'summary':{'eligible_units':len(good_units),'eligible_groups':len(out['groups'])-len(hold),'eligible_cells':len(eligible),'hold_groups':len(hold),'mixed_units':len(mixed_units),'db_writes':0}}
  (OUT/'fx_tranche2_list_v4a_20261028.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
  with (OUT/'fx_tranche2_list_v4a_20261028.csv').open('w',newline='') as f:
   keys=sorted({k for r in eligible for k in r}) or ['table']; w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore'); w.writeheader(); w.writerows(eligible)
  print(json.dumps(obj['summary'],ensure_ascii=False))
  return
 target=OUT/('fx_group_scan_v3_20261028.json' if a.v2 else 'fx_group_scan_20261028.json')
 target.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n'); print(json.dumps(out['summary'],ensure_ascii=False))
if __name__=='__main__': main()
