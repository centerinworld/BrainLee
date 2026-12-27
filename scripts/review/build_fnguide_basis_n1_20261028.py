#!/usr/bin/env python3
"""Read-only N1 parent-basis candidate builder."""
from __future__ import annotations
import csv,json,random,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth, fin_norm
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=2e6
def main():
 c=connect_primary_db(timeout=900,readonly=True); fx={str(x[0]) for x in c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}; rows=[dict(r) for r in c.execute("SELECT * FROM financial_data WHERE year BETWEEN 2023 AND 2025 ORDER BY stock_code,year,quarter,id").fetchall()]; c.close()
 out=[]; holds=[]; counts=Counter()
 for r in rows:
  code=str(r['stock_code']); y=int(r['year']); q=int(r.get('quarter') or 0); fs=str(r.get('report_type') or 'CFS')
  if code in fx or fs!='CFS': continue
  eff=fin_norm.effective_fs(code,y,fs); kind=fin_truth.financial_column_kind(r,'net_income'); exp=fin_truth.expected_financial_fnguide_basis(code,y,q,eff,'net_income',kind)
  if exp is None: holds.append({'id':r.get('id'),'stock_code':code,'year':y,'quarter':q,'raw_fs':fs,'fs_effective':eff,'reason':'UNSCANNED'}); continue
  raw_id=fin_norm.raw(code,y,0 if q in (0,4) else q,eff,'net_income')
  if raw_id is None or not close(r.get('net_income'),raw_id) or close(r.get('net_income'),exp): continue
  next_raw=fin_norm.raw(code,y+1,0 if q in (0,4) else q,eff,'net_income','frmtrm_q_amount' if q not in (0,4) else 'frmtrm_amount')
  grade='DART2' if q not in (0,4) and close(raw_id,next_raw) else ('FG' if next_raw is not None else 'DART1')
  status='DB_ERROR' if grade in ('DART2','FG') else 'UNCONFIRMED'
  out.append({'id':r.get('id'),'stock_code':code,'year':y,'quarter':q,'raw_fs':fs,'fs_effective':eff,'field':'net_income','kind':kind,'db':r.get('net_income'),'expected':exp,'raw_profitloss':raw_id,'evidence_grade':grade,'status':status,'group_check':'pending'}); counts[(y,fs,grade,kind,status)]+=1
 payload={'read_only':True,'db_writes':0,'policy_ref':'user_policy_20261028_fnguide_convention','rows':out,'holds':holds,'summary':{str(k):v for k,v in counts.items()},'sample_10_seed_20261028':random.Random(20261028).sample(out,min(10,len(out)))}
 (ROOT/'research_outputs/fnguide_basis_n1_netincome_20261028.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
 with (ROOT/'research_outputs/fnguide_basis_n1_netincome_20261028.csv').open('w',newline='') as f:
  cols=['id','stock_code','year','quarter','raw_fs','fs_effective','field','kind','db','expected','raw_profitloss','evidence_grade','status','group_check']; w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(out)
 print(json.dumps({'candidates':len(out),'holds':len(holds),'db_writes':0,'grades':dict(Counter(x['evidence_grade'] for x in out))},ensure_ascii=False))
if __name__=='__main__': main()
