#!/usr/bin/env python3
import gzip,json,hashlib,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm,fiscal_period
FIELDS=('revenue','operating_profit','net_income'); IDS={'revenue':('ifrs-full_Revenue','ifrs_Revenue'),'operating_profit':('ifrs-full_OperatingIncomeLoss','ifrs_OperatingIncomeLoss'),'net_income':('ifrs-full_ProfitLoss','ifrs_ProfitLoss')}
T=2_000_000.0
def path(code,y,q):
 by,bq=fin_norm.dart_key_for_fiscal(str(code),int(y),int(q));return ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{by}_{bq}_OFS.json.gz'
def load(p):
 if not p.exists():return []
 with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def pick(doc,f):
 for r in doc:
  if r.get('account_id') in IDS[f] and r.get('sj_div') in ('IS','CIS'):return r
 return None
def n(x):
 try:return float(str(x).replace(',',''))
 except:return None
def annual(code,y,f):
 curp=path(code,y,0);cur=pick(load(curp),f); nxtp=path(code,y+1,0);nxt=pick(load(nxtp),f); src=nxt if nxt and n(nxt.get('frmtrm_amount')) is not None else cur; col='frmtrm_amount' if src is nxt else 'thstrm_amount';return (n(src.get(col)) if src else None,src,str(nxtp if src is nxt else curp),col)
def main():
 c=connect_primary_db(readonly=True,timeout=900); audit=json.loads((ROOT/'research_outputs/ofs_q4_annual_audit_20261107.json').read_text()); candidates=[];q4_rows=[];fill_rows=[];stats=Counter()
 for r in audit['mismatch_rows']:
  if r['category']!='ANNUAL_OK_Q4_ERROR':continue
  if r['q4_db'] is None or r['q4_policy'] is None or abs(float(r['q4_db'])-float(r['q4_policy']))<=T:continue
  # Directly reopen both raw files; values in audit are not reused as evidence.
  q3p=path(r['stock_code'],r['year'],3); q3=pick(load(q3p),r['field']); ap=path(r['stock_code'],r['year'],0); ar=pick(load(ap),r['field'])
  if not q3 or not ar: stats['q4_raw_missing']+=1;continue
  av=n(ar.get('frmtrm_amount')) if n(ar.get('frmtrm_amount')) is not None else n(ar.get('thstrm_amount')); y3=n(q3.get('thstrm_add_amount')); after=None if av is None or y3 is None else av-y3
  if after is None:stats['q4_expected_none']+=1;continue
  row={'row_id':int(r['q4_row_id']),'table':'financial_data','field':r['field'],'op':'UPDATE','before':r['q4_db'],'after':after,'source':'dart_raw; Q4=D6','as_of':'2026-11-07','rcept_no':q3.get('rcept_no'),'account_id':q3.get('account_id'),'formula':'annual_policy - Q3 thstrm_add_amount','evidence':{'annual_file':str(ap),'q3_file':str(q3p),'annual_column':'frmtrm_amount_or_thstrm_amount','q3_column':'thstrm_add_amount'}};candidates.append(row);q4_rows.append(row)
 # Existing annual rows with NULL fields only.
 for code,y,rid,*vals in c.execute("SELECT stock_code,year,id,revenue,operating_profit,net_income FROM financial_data WHERE report_type='OFS' AND quarter=0 AND is_annual=true ORDER BY stock_code,year,id").fetchall():
  code=str(code);y=int(y)
  if code.startswith('9') or y>2026 or fiscal_period.fiscal_month(code)!=12:continue
  for f,cur in zip(FIELDS,vals):
   if cur is not None:continue
   av,ar,ap,acol=annual(code,y,f)
   if av is None or ar is None:stats['annual_raw_missing']+=1;continue
   row={'row_id':int(rid),'table':'financial_data','field':f,'op':'UPDATE','before':None,'after':av,'source':'dart_raw; annual_null_fill','as_of':'2026-11-07','rcept_no':ar.get('rcept_no'),'account_id':ar.get('account_id'),'formula':acol,'evidence':{'annual_file':ap,'annual_column':acol}};candidates.append(row);fill_rows.append(row)
 ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'artifact':'ofs_q4_annual_fix_20261107','read_only':True,'db_writes':0,'candidates':candidates,'summary':{'candidate_hash':ch,'planned_cells':len(candidates)},'candidate_hash':ch,'counts':{'q4_fix':len(q4_rows),'annual_null_fill':len(fill_rows),'total':len(candidates),'q4_raw_missing':stats['q4_raw_missing'],'q4_expected_none':stats['q4_expected_none'],'annual_raw_missing':stats['annual_raw_missing']},'assertions':{'rcept_no_null':sum(x.get('rcept_no') is None for x in candidates),'account_id_null':sum(x.get('account_id') is None for x in candidates),'formula_null':sum(x.get('formula') is None for x in candidates)},'dry_run':{'executed':False}}
 assert out['assertions']=={'rcept_no_null':0,'account_id_null':0,'formula_null':0}
 (ROOT/'research_outputs/ofs_q4_annual_fix_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/ofs_q4_annual_fix_20261107.json'),'counts':out['counts'],'candidate_hash':ch,'assertions':out['assertions'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
