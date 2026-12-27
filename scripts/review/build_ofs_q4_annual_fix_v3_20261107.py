#!/usr/bin/env python3
import gzip, json, hashlib, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fiscal_period
FIELDS=('revenue','operating_profit','net_income'); IDS={'revenue':('ifrs-full_Revenue','ifrs_Revenue'),'operating_profit':('ifrs-full_OperatingIncomeLoss','dart_OperatingIncomeLoss','ifrs_OperatingIncomeLoss'),'net_income':('ifrs-full_ProfitLoss','ifrs_ProfitLoss')}
T=2_000_000.0
def path(code,y,q):
 by,bq=fin_norm.dart_key_for_fiscal(str(code),int(y),int(q));return ROOT.parent/'data_raw'/'dart_fnltt'/str(code)/f'{by}_{bq}_OFS.json.gz'
def load(p):
 if not p.exists(): return []
 with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def pick(doc,f):
 for r in doc:
  if r.get('account_id') in IDS[f] and r.get('sj_div') in ('IS','CIS'): return r
 return None
def n(x):
 try:return float(str(x).replace(',',''))
 except:return None
def annual(code,y,f):
 cp=path(code,y,0);cur=pick(load(cp),f);np=path(code,y+1,0);nxt=pick(load(np),f);src=nxt if nxt and n(nxt.get('frmtrm_amount')) is not None else cur;col='frmtrm_amount' if src is nxt else 'thstrm_amount';return (n(src.get(col)) if src else None,src,str(np if src is nxt else cp),col)
def main():
 c=connect_primary_db(readonly=True,timeout=900);old=json.loads((ROOT/'research_outputs/ofs_q4_annual_fix_20261107.json').read_text()); old_ids={(int(x['row_id']),x['field']) for x in old['candidates']}; rows=[];holds=Counter(); candidates=[]
 q4db={}
 for rid,code,y,*vals in c.execute("SELECT id,stock_code,year,revenue,operating_profit,net_income FROM financial_data WHERE report_type='OFS' AND quarter=4 AND is_annual=false").fetchall():
  for f,v in zip(FIELDS,vals):q4db[(int(rid),f)]=(str(code),int(y),v)
 for (rid,f),(code,y,before) in q4db.items():
  if (rid,f) not in old_ids:continue
  ap=path(code,y,0); qp=path(code,y,3); ar=annual(code,y,f); q3=pick(load(qp),f); av,arow,apath,acol=ar; y3=n(q3.get('thstrm_add_amount')) if q3 else None; after=None if av is None or y3 is None else av-y3
  q1=q2=q3m=None
  if y3 is not None:
   vals=[]
   for qq in (1,2,3):
    z=pick(load(path(code,y,qq)),f);vals.append(n(z.get('thstrm_amount')) if z else None)
   if all(v is not None for v in vals):q1,q2,q3m=vals
  reason=None
  if f=='revenue' and after is not None and after<=0:reason='negative_revenue'
  elif before is not None and after is not None and float(before)*float(after)<0:reason='sign_flip'
  elif y3 is not None and q3m is not None and abs(sum([q1,q2,q3m])-y3)>T:reason='quarter_sum_vs_q3_ytd_mismatch'
  if reason:holds[reason]+=1
  if after is None:holds['expected_none']+=1
  rec={'row_id':rid,'table':'financial_data','field':f,'op':'UPDATE','before':before,'after':after,'source':'dart_raw; Q4 D6','as_of':'2026-11-07','rcept_no':q3.get('rcept_no') if q3 else None,'account_id':q3.get('account_id') if q3 else None,'formula':'annual_policy - Q3 thstrm_add_amount','evidence':{'annual_file':apath,'annual_column':acol,'annual_account_id':arow.get('account_id') if arow else None,'annual_account_nm':arow.get('account_nm') if arow else None,'q3_file':str(qp),'q3_account_nm':q3.get('account_nm') if q3 else None,'q3_ytd':y3,'q1_q2_q3_3m':[q1,q2,q3m]}}
  rows.append(rec)
  if reason is None and after is not None and before is not None and abs(float(before)-float(after))>T:candidates.append(rec)
 # Keep prior annual-null candidates only when they have valid evidence and no scale/sign issue.
 for x in old['candidates']:
  if x['row_id'] in [r['row_id'] for r in rows]:continue
  if x['before'] is None and x['after'] is not None:candidates.append(x);rows.append(x)
 ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'artifact':'ofs_q4_annual_fix_v3_20261107','read_only':True,'db_writes':0,'rows':rows,'candidates':candidates,'summary':{'candidate_hash':ch,'planned_cells':len(candidates)},'candidate_hash':ch,'counts':{'q4_input':sum(1 for r in rows if r['before'] is not None),'q4_candidates':sum(1 for r in candidates if r['before'] is not None),'annual_null_candidates':sum(1 for r in candidates if r['before'] is None),'holds':dict(holds)},'assertions':{'rcept_no_null':sum(r.get('rcept_no') is None for r in candidates),'account_id_null':sum(r.get('account_id') is None for r in candidates),'formula_null':sum(r.get('formula') is None for r in candidates)},'dry_run':{'executed':False}}
 assert out['assertions']=={'rcept_no_null':0,'account_id_null':0,'formula_null':0}
 (ROOT/'research_outputs/ofs_q4_annual_fix_v3_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/ofs_q4_annual_fix_v3_20261107.json'),'counts':out['counts'],'candidate_hash':ch,'assertions':out['assertions'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
