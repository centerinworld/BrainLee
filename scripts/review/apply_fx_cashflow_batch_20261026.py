#!/usr/bin/env python3
"""Read-only batch plan for FX cash-flow corrections; --apply intentionally absent."""
import json,subprocess,sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
def main():
 p=json.load(open(ROOT/'research_outputs/fx_reviewed_cell_20261012_rows_20261026.json'))['rows']
 wanted=[x for x in p if x.get('status')=='불일치' and x.get('mismatch_type') in ('≈환율배(미환산)','≈누적·3개월 혼동') and x.get('value') is not None]
 c=connect_primary_db(timeout=120,readonly=True); plan=[]; drift=[]
 for x in wanted:
  r=c.execute(f"select id,{x['field']} from cash_flow_data where id=?",(x['id'],)).fetchone()
  if r is None: drift.append({'id':x['id'],'reason':'missing source'}); continue
  cur=float(r[1]); new=float(x['value']);
  if abs(cur-float(x['db_value']))>0.01: drift.append({'id':x['id'],'field':x['field'],'reason':'DRIFT','expected':x['db_value'],'actual':cur}); continue
  plan.append({'id':x['id'],'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'field':x['field'],'current':cur,'new':new,'currency':x.get('currency'),'mismatch_type':x.get('mismatch_type')})
 out={'mode':'dry-run','executed_at':datetime.now().astimezone().isoformat(timespec='seconds'),'git_commit':subprocess.check_output(['git','rev-parse','--short=7','HEAD'],cwd=ROOT,text=True).strip(),'git_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),'db_write':False,'approval_ref':'user_approved_20261026_fx_cashflow_batch','candidate_count':len(plan),'drift_count':len(drift),'plan':plan,'drift':drift}
 (ROOT/'research_outputs/fx_cashflow_batch_dryrun_20261026.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str))
 print(json.dumps({'candidate_count':len(plan),'drift_count':len(drift),'years':{str(y):sum(x['year']==y for x in plan) for y in sorted({x['year'] for x in plan})},'output':'research_outputs/fx_cashflow_batch_dryrun_20261026.json'},ensure_ascii=False))
if __name__=='__main__': main()
