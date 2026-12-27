#!/usr/bin/env python3
"""Read-only 2023+ FnGuide-basis error candidates with DART evidence grades."""
from __future__ import annotations
import csv,json,sys,random
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth, fin_norm
FIELDS=('revenue','operating_profit','net_income')
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def raw(code,y,q,fs,f,col=None): return fin_norm.raw(code,y,q,fs,f,col) if col else fin_norm.raw(code,y,q,fs,f)
def main():
 c=connect_primary_db(timeout=900,readonly=True); fx={str(r[0]) for r in c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}; rows=[dict(r) for r in c.execute("SELECT * FROM financial_data WHERE year BETWEEN 2023 AND 2025 ORDER BY stock_code,year,quarter,id").fetchall()]; c.close()
 out=[]; unscanned=[]; counts=Counter(); by={(str(r['stock_code']),int(r['year']),int(r.get('quarter') or 0),str(r.get('report_type') or 'CFS')):r for r in rows}
 for r in rows:
  code=str(r['stock_code']); y=int(r['year']); q=int(r.get('quarter') or 0); fs=str(r.get('report_type') or 'CFS')
  if code in fx or q not in (0,1,2,3,4): continue
  kind=fin_truth.financial_column_kind(r,'revenue')
  for f in FIELDS:
   kind=fin_truth.financial_column_kind(r,f); exp=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,f,kind)
   if exp is None:
    unscanned.append({'id':r.get('id'),'stock_code':code,'year':y,'quarter':q,'fs':fs,'field':f,'kind':kind,'status':'UNSCANNED'}); continue
   db=r.get(f)
   if db is not None and abs(float(db)-float(exp))<=2_000_000: continue
   fg=None
   try:
    from compare_db_vs_fnguide_raw_20261003 import parse_code
    fg=parse_code(code)[0].get((y,q,fs),{}).get(f)
   except Exception: pass
   if fg is not None: grade='FG'; status='DB_ERROR' if close(fg,exp) and not close(fg,db) else ('DB_OK_FNGUIDE_DIFF' if close(fg,db) else 'UNRESOLVED')
   else:
    cur=raw(code,y,0 if q in (0,4) else q,fs,f); comp=raw(code,y+1,0 if q in (0,4) else q,fs,f,'frmtrm_q_amount' if q not in (0,4) else 'frmtrm_amount')
    grade='DART2' if q not in (0,4) and close(cur,comp) else ('DART2' if q in (0,4) and comp is not None else 'DART1')
    status='DB_ERROR' if grade=='DART2' else 'UNCONFIRMED'
   cause='unit' if db is not None and exp not in (None,0) and abs(abs(float(db)/float(exp))-1000)<20 else ('account_or_fs' if f=='net_income' else 'source_or_other')
   rec={'id':r.get('id'),'stock_code':code,'year':y,'quarter':q,'fs':fs,'field':f,'kind':kind,'db':db,'expected':exp,'evidence_grade':grade,'status':status,'fnguide_value':fg,'cause':cause,'rcept_no':None,'group_check':'pending'}
   out.append(rec); counts[(status,grade,cause,y)]+=1
 payload={'read_only':True,'db_writes':0,'policy_ref':'user_policy_20261028_fnguide_convention','candidates':out,'unscanned':unscanned,'summary':{str(k):v for k,v in counts.items()},'sample_10_seed_20261028':random.Random(20261028).sample(out,min(10,len(out)))}
 (ROOT/'research_outputs/fnguide_basis_errors_2023plus_20261028.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
 with (ROOT/'research_outputs/fnguide_basis_errors_2023plus_20261028.csv').open('w',newline='') as f:
  cols=['id','stock_code','year','quarter','fs','field','kind','db','expected','evidence_grade','status','fnguide_value','cause','rcept_no','group_check']; w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(out)
 print(json.dumps({'candidates':len(out),'unscanned':len(unscanned),'db_writes':0,'status_counts':dict(Counter(x['status'] for x in out))},ensure_ascii=False))
if __name__=='__main__': main()
