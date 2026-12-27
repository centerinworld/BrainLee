#!/usr/bin/env python3
"""Build a read-only, group-complete parent-net-income correction list."""
from __future__ import annotations
import csv,json,random,sys
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm,fin_truth,fin_checks
OWN='ifrs-full_ProfitLossAttributableToOwnersOfParent';TOTAL='ifrs-full_ProfitLoss'
def close(a,b,tol=2_000_000): return a is not None and b is not None and abs(float(a)-float(b))<=tol
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 fx={str(r[0]) for r in c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
 all_rows=[dict(r) for r in c.execute("SELECT * FROM financial_data WHERE year BETWEEN 2023 AND 2025 AND report_type='CFS' ORDER BY stock_code,year,quarter,id").fetchall()]
 cache={}
 def raw(code,y,q,acct,col='thstrm_amount'):
  k=(str(code),int(y),int(q),acct,col)
  if k not in cache: cache[k]=fin_norm.raw_account(code,y,q,'CFS',acct,col)
  return cache[k]
 groups=defaultdict(list)
 for r in all_rows:
  code,y=str(r['stock_code']),int(r['year'])
  if code not in fx: groups[(code,y,'CFS')].append(r)
 candidates=[]; ev={}
 for r in all_rows:
  code,y,q=str(r['stock_code']),int(r['year']),int(r.get('quarter') or 0)
  if code in fx or not 2023<=y<=2025: continue
  kind=fin_truth.financial_column_kind(r,'net_income'); db=r.get('net_income')
  if kind not in ('is_quarter','is_annual','is_derived_q4'): continue
  sq=q if kind=='is_quarter' else 0; total=raw(code,y,sq,TOTAL); owner=raw(code,y,sq,OWN)
  if total is None or owner is None or db is None or not close(db,total) or close(db,owner): continue
  fr=c.execute("SELECT fnguide_value FROM financial_field_verification WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type='CFS' AND field='net_income' ORDER BY verified_at DESC NULLS LAST LIMIT 1",(code,y,q)).fetchone(); fg=None if not fr else fr[0]
  dart2=raw(code,y+1,q,OWN,'frmtrm_q_amount') if kind=='is_quarter' else None
  grade='DART2' if close(owner,dart2) else ('FG' if fg is not None and close(fg,owner,max(2_000_000,abs(float(owner))*.01)) else 'DART1')
  x={'table':'financial_data','id':r['id'],'stock_code':code,'year':y,'quarter':q,'fs':'CFS','field':'net_income','kind':kind,'db':db,'profitloss':total,'owners_parent':owner,'dart2_owner':dart2,'corrected_value':owner,'evidence_grade':grade,'fnguide':fg}
  candidates.append(x);ev[(code,y,q,r['id'])]=x
 passed=[];holds=[];states=[]; corrections={}
 for key,src in groups.items():
  code,y,fs=key; cg=[x for x in candidates if (x['stock_code'],x['year'],x['fs'])==key]
  if not cg: continue
  reason=None
  if any(x['evidence_grade']=='DART1' for x in cg): reason='DART1_PRESENT'
  corr={}; items=[]
  if not reason:
   for r in src:
    q=int(r.get('quarter') or 0); kind=fin_truth.financial_column_kind(r,'net_income'); x=ev.get((code,y,q,r['id']))
    if x: corr[('financial_data',r['id'],'net_income')]=x['corrected_value'];items.append(x)
   if items:
    for r in src:
     q=int(r.get('quarter') or 0);kind=fin_truth.financial_column_kind(r,'net_income')
     if q==4 and (kind=='is_derived_q4' or bool(r.get('is_annual'))):
      kk='is_derived_q4' if kind=='is_derived_q4' else 'is_annual'; exp=fin_truth.expected_financial_fnguide_basis(code,y,4 if kk=='is_derived_q4' else 0,fs,'net_income',kk)
      if exp is None: reason='EXPECTED_Q4_UNRESOLVED';break
      corr[('financial_data',r['id'],'net_income')]=exp;items.append({'table':'financial_data','id':r['id'],'stock_code':code,'year':y,'quarter':q,'fs':fs,'field':'net_income','kind':kind,'db':r.get('net_income'),'corrected_value':exp,'evidence_grade':'DERIVED_FROM_GROUP','fnguide':None})
   if not reason:
    checks=fin_checks.check_financial_groups([dict(z,field='net_income') for z in src],corr)
    if not checks or not all(z.get('pass') for z in checks): reason='GROUP_CHECK_FAILED'
    elif {int(r.get('quarter') or 0) for r in src}!={0,1,2,3,4}: reason='MISSING_PERIOD_ROW'
  if reason: holds.append({'key':key,'reason':reason,'ids':[x['id'] for x in items]});states.append({'key':key,'after':'HOLD','reason':reason})
  else: corrections.update(corr);passed.extend(items);states.append({'key':key,'after':'PASS'})
 before=fin_checks.check_financial_groups([dict(z,field='net_income') for z in all_rows],{})
 after=fin_checks.check_financial_groups([dict(z,field='net_income') for z in all_rows],corrections)
 b={tuple(x['key']):x for x in before};a={tuple(x['key']):x for x in after};trans=Counter(('pass' if b.get(k,{}).get('pass') else 'fail','pass' if a.get(k,{}).get('pass') else 'fail') for k in set(b)|set(a))
 measured={int(r[0]) for r in c.execute("SELECT f.id FROM financial_data f JOIN financial_field_verification v ON v.stock_code=f.stock_code AND v.year=f.year AND v.quarter=f.quarter AND v.report_type=f.report_type WHERE v.run_id=%s AND v.field='net_income'",('field_verif_20261027_100520',)).fetchall()}
 obj={'read_only':True,'db_writes':0,'approval_ref':'user_approved_20261029_n1_parent','rows':passed,'holds':holds,'summary':{'candidates_before_group_filter':len(candidates),'candidate_groups':len({(x['stock_code'],x['year'],x['fs']) for x in candidates}),'passed_groups':len({(x['stock_code'],x['year'],x['fs']) for x in passed}),'passed_cells':len(passed),'by_kind_grade':{str(k):v for k,v in Counter((x['kind'],x['evidence_grade']) for x in passed).items()},'holds_by_reason':dict(Counter(x['reason'] for x in holds)),'transition':{str(k):v for k,v in trans.items()},'measured_inconsistency_to_match_cells':sum(int(x['id']) in measured for x in passed)},'group_states':states,'sample_10_seed_20261029':random.Random(20261029).sample(passed,min(10,len(passed))),'group_000080_2023':[x for x in passed if x['stock_code']=='000080' and x['year']==2023]}
 (ROOT/'research_outputs/n1_parent_netincome_20261028_v3.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
 with (ROOT/'research_outputs/n1_parent_netincome_20261028_v3.csv').open('w',newline='') as f:
  cols=list(passed[0]) if passed else ['id'];w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(passed)
 print(json.dumps(obj['summary'],ensure_ascii=False))
if __name__=='__main__':main()
