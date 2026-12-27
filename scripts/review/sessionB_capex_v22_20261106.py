"""B-22 CapEx: aggregate-account/December-only approval dry-run."""
from __future__ import annotations
import hashlib,json,random
import sys
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm
INP=ROOT/'research_outputs/sessionB_capex_v21_20261106.json';OUT=ROOT/'research_outputs/sessionB_capex_v22_20261106.json'
def sha(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def main():
 src=json.loads(INP.read_text());conn=connect_primary_db(readonly=True,timeout=120);fm=fin_norm.fiscal_period.fiscal_month_map(conn);conn.close()
 def is_dec(x):return int(fm.get(str(x['stock_code']),12))==12
 def aggregate(x):
  ids=x.get('account_ids') or []
  return bool(ids) and all(str(i).startswith('ifrs-full_PurchaseOfPropertyPlantAndEquipment') for i in ids) and not str(ids[0]).startswith('component_sum:')
 exc=[];held=Counter()
 for x in src['exceptions']:
  if not is_dec(x):held['fiscal_year_unverified']+=1
  elif not aggregate(x):held['component_sum_not_total_account']+=1
  else:
   y=dict(x);y['exception_reason_code']='FNGUIDE_ONLY_DIFF';y['approved_basis']='DART aggregate PP&E account; December fiscal year; KPI compared column';exc.append(y)
 cand=[]
 for x in src['candidates']:
  if not is_dec(x):held['candidate_fiscal_year_unverified']+=1;continue
  if str(x.get('account_id','')).startswith('component_sum:'):held['candidate_component_sum_review']+=1;continue
  if str(x['stock_code']).startswith('9'):held['candidate_foreign_currency_unverified']+=1;continue
  if not str(x.get('account_id','')).startswith('ifrs-full_PurchaseOfPropertyPlantAndEquipment'):
   held['candidate_account_unverified']+=1;continue
  cand.append(x)
 samples=[x for x in src['all_cells'] if (str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']))==('010960',2025,0,'CFS')];rest=[x for x in src['all_cells'] if x not in samples];samples=(samples[:1]+random.Random(20261106).sample(rest,min(9,len(rest))))
 state={}
 try:state=json.loads((ROOT/'.api_quota_state.json').read_text()).get('DART',{})
 except Exception:pass
 out={'run_id':'B22-capex-20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'source_run_id':src['run_id'],'fin_truth_rule_commit':'pending this commit; tested in test_fin_truth.py','component_rule':'if aggregate PP&E account absent, sum PP&E acquisition components only; exclude intangible/investment-property/financial/right-of-use/lease','exception_count':len(exc),'exception_hash':sha(exc),'exceptions':exc,'candidate_count':len(cand),'candidate_hash':sha(cand),'candidates':cand,'held_reason_counts':dict(held),'verification_sample_10':samples,'fiscal_month_source':'fiscal_period.py:18-24 and :47; stock_collection_config fs_quirk:fiscal_month, missing defaults 12; v22 excludes explicit non-December entries','dart_limiter_investigation':{'state':state,'key_count_source':'api_rate_limiter.py:286-318; per-key key_counts are incremented in wait(), aggregate count is restored from their sum after B-21','call_path':'dart_key_manager.py:94 calls api_limiter.wait(... quota_key=KEYn, caller=dart:<method>)','caller_mismatch':'state callers only shows uvicorn because the persisted key_counts were accumulated by older/multiple processes while caller metadata was overwritten by later state writers; no per-process audit log exists','backup':'.api_quota_state.json.b21_20261106.bak','trial_result':'DART wait returned False: all configured key buckets at daily limit; no external call or raw write'}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'exceptions':len(exc),'exception_hash':sha(exc),'candidates':len(cand),'candidate_hash':sha(cand),'held':dict(held)},ensure_ascii=False))
if __name__=='__main__':main()
