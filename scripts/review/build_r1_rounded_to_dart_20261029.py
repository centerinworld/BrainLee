#!/usr/bin/env python3
"""Read-only R1 list: replace rounded DB values with matching DART originals."""
import csv,json,random,sys
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm,fin_truth,fin_checks
FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
IS={'revenue','operating_profit','net_income'}
def near(a,b,tol=2_000_000): return a is not None and b is not None and abs(float(a)-float(b))<=tol
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 fx={str(x[0]) for x in c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
 n1=json.loads((ROOT/'research_outputs/n1_parent_netincome_20261028_v3.json').read_text())
 n1_ids={int(x['id']) for x in n1.get('rows',[])}
 ver=[tuple(z) for z in c.execute("SELECT stock_code,year,quarter,report_type,field,db_value,fnguide_value FROM financial_field_verification WHERE status='원인 조사' AND fnguide_value IS NOT NULL AND field IN ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity') AND year BETWEEN 2023 AND 2026").fetchall()]
 keys=sorted({(str(z[0]),int(z[1]),int(z[2]),str(z[3])) for z in ver if str(z[0]) not in fx})
 if not keys: raise SystemExit('NO_VERIFICATION_SEEDS')
 clauses=' OR '.join(['(stock_code=%s AND year=%s AND quarter=%s AND report_type=%s)']*len(keys))
 params=[v for k in keys for v in k]
 dbrows=[dict(r) for r in c.execute('SELECT * FROM financial_data WHERE '+clauses+' ORDER BY stock_code,year,quarter,id',params).fetchall()]
 # Expand only to the same stock-year groups for Q4/annual-chain checks; never scan the DB globally.
 sy=sorted({(k[0],k[1],k[3]) for k in keys})
 clause2=' OR '.join(['(stock_code=%s AND year=%s AND report_type=%s)']*len(sy));params2=[v for k in sy for v in k]
 expanded=[dict(r) for r in c.execute('SELECT * FROM financial_data WHERE '+clause2+' ORDER BY stock_code,year,quarter,id',params2).fetchall()]
 byid={int(r['id']):r for r in dbrows}
 byid.update({int(r['id']):r for r in expanded});dbrows=list(byid.values())
 fgmap={(str(z[0]),int(z[1]),int(z[2]),str(z[3]),str(z[4])):z[6] for z in ver}
 out=[]; groups=defaultdict(list); seen=Counter(); cache={}
 def raw(code,y,q,field,fs='CFS',col='thstrm_amount'):
  k=(str(code),int(y),int(q),field,fs,col)
  if k not in cache: cache[k]=fin_norm.raw(code,y,q,fs,field,col)
  return cache[k]
 for r in dbrows:
  code,y,q,fs=str(r['stock_code']),int(r['year']),int(r.get('quarter') or 0),str(r.get('report_type') or 'CFS')
  if code in fx or int(r.get('id')) in n1_ids: continue
  kind=fin_truth.financial_column_kind(r,'net_income')
  for field in FIELDS:
   db=r.get(field)
   if db is None: continue
   if field in IS:
    fk=kind if field=='net_income' else fin_truth.financial_column_kind(r,field)
    if fk not in ('is_quarter','is_annual'): continue
    sq=q if fk=='is_quarter' else 0
    dart=raw(code,y,sq,field,fs)
    exp=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,field,fk)
   else:
    fk=fin_truth.financial_column_kind(r,field)
    if fk not in ('bs_quarter','bs_annual'): continue
    sq=q if fk=='bs_quarter' else 0;dart=raw(code,y,sq,field,fs);exp=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,field,fk)
   if dart is None or abs(float(db)-float(dart))<=2_000_000: continue
   fg=fgmap.get((code,y,q,fs,field))
   if field in IS and fk in ('is_annual',):
    if exp is None or abs(float(exp)-float(dart))>2_000_000: continue
   elif not near(fg,dart): continue
   ratio=abs(float(db)-float(dart))/max(abs(float(dart)),1)
   typ='eok' if abs(float(db) % 100000000) < 0.01 else ('mil' if abs(float(db) % 1000000) < 0.01 else 'other')
   rec={'table':'financial_data','id':r['id'],'stock_code':code,'year':y,'quarter':q,'fs':'CFS','field':field,'kind':fk,'current_value':db,'dart_value':dart,'fnguide_value':fg,'corrected_value':dart,'rounding_type':typ,'db_dart_diff_pct':ratio*100,'rcept_no':r.get('rcept_no'),'source':'FG+DART','group_check':'pending'}
   out.append(rec);groups[(code,y,'CFS',field)].append(rec);seen[(y,q,field,typ)]+=1
 # Add Q4 residual and annual copy only for changed IS groups.
 for (code,y,fs,field), changed in list(groups.items()):
  if field not in IS: continue
  rows=[r for r in dbrows if str(r['stock_code'])==code and int(r['year'])==y and str(r.get('report_type') or 'CFS')==fs]
  if not any(int(r.get('quarter') or 0) in (1,2,3) or int(r.get('quarter') or 0)==0 for r in rows): continue
  for r in rows:
   q=int(r.get('quarter') or 0)
   if q!=4: continue
   kind='is_annual' if r.get('is_annual') else 'is_derived_q4'
   val=fin_truth.expected_financial_fnguide_basis(code,y,0 if kind=='is_annual' else 4,fs,field,kind)
   if val is None: continue
   if not any(int(x['id'])==int(r['id']) for x in out): out.append({'table':'financial_data','id':r['id'],'stock_code':code,'year':y,'quarter':4,'fs':fs,'field':field,'kind':kind,'current_value':r.get(field),'dart_value':None,'fnguide_value':None,'corrected_value':val,'rounding_type':'q4_chain','db_dart_diff_pct':None,'rcept_no':r.get('rcept_no'),'source':'policy_q4_chain','group_check':'pending'})
 # Group checks for net income; other fields are included as candidates but do not invent Q4.
 corrections={('financial_data',x['id'],x['field']):x['corrected_value'] for x in out}
 checkrows=[dict(r,field='net_income') for r in dbrows if str(r.get('report_type') or 'CFS')=='CFS']
 checks=fin_checks.check_financial_groups(checkrows,corrections)
 checkmap={tuple(x['key']):x for x in checks}
 for x in out: x['group_check']=checkmap.get((x['stock_code'],x['year'],'CFS'),{}).get('pass',True)
 before=fin_checks.check_financial_groups(checkrows,{})
 trans=Counter(('pass' if z.get('pass') else 'fail','pass' if checkmap.get(tuple(z['key']),{}).get('pass') else 'fail') for z in before)
 obj={'read_only':True,'db_writes':0,'approval_ref':'user_approved_20261029_r1_rounded','rows':out,'summary':{'cells':len(out),'groups':len(groups),'by_year_quarter_field_type':{str(k):v for k,v in seen.items()},'group_transition':{str(k):v for k,v in trans.items()},'measurement_impact_estimate':sum(1 for x in out if x['group_check'])},'sample_10_seed_20261029':random.Random(20261029).sample(out,min(10,len(out))),'sample_non_rounding_5':[x for x in out if x['rounding_type']=='other'][:5]}
 (ROOT/'research_outputs/r1_rounded_to_dart_20261029.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
 with (ROOT/'research_outputs/r1_rounded_to_dart_20261029.csv').open('w',newline='') as f:
  cols=list(out[0]) if out else ['id'];w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(out)
 print(json.dumps(obj['summary'],ensure_ascii=False))
if __name__=='__main__':main()
