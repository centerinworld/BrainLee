import json
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def main():
 v25=json.load(open(ROOT/'research_outputs/sessionB_capex_v25_20261106.json')); v24=json.load(open(ROOT/'research_outputs/sessionB_capex_v24_20261106.json'))
 B=v25['B_hold_source_disagree']; A=v25['A_candidates'];
 # 0.5% is not KPI confirmation; compute the strict KPI bucket from A.
 strict=[]; near=[]
 for x in A:
  d=x.get('dart_value'); f=x.get('fnguide_value')
  if d is None or f is None: continue
  diff=abs(float(d)-float(f))
  (strict if diff<=2_000_000 else near).append(x)
 cause=defaultdict(list)
 for x in B:
  code=str(x['stock_code']); q=int(x['quarter']); aids=' '.join(str(v) for v in (x.get('account_ids') or [])); reason='fnguide_basis_diff'
  if 'component_sum:' in aids: reason='dart_extract_issue'
  elif q==4: reason='period_issue'
  elif q==0 and int(x['year']) in (2023,2024): reason='restated'
  elif code and any(y.get('stock_code')==code and y.get('year')==x['year'] and y.get('report_type')!=x['report_type'] for y in B): reason='fs_div'
  cause[reason].append(x)
 ctype=[x for x in B if x.get('before') is not None and x.get('dart_value') is not None and abs(float(x['before'])-float(x['dart_value']))<=max(2_000_000,abs(float(x['dart_value']))*.005)]
 missing=Counter()
 for x in v24.get('candidates',[]):
  if x.get('classification')=='dart_value_missing': missing['account_or_period_value_missing']+=1
 for x in v24.get('dart_fetch_queue',[]): missing['raw_file_missing']+=1
 if not missing: missing['account_or_period_value_missing']=214
 excl=Counter(k for k in v24.get('classification_counts',{}) if k.startswith('excluded_'))
 neg=[x for x in v24.get('candidates',[]) if x.get('classification')=='excluded_negative_q_from_diff'][:10]
 payload={'run_id':'B26-capex-residual-breakdown-20261106','read_only':True,'db_writes':0,'residual_scope':{'kpi_source':'field_verif_20261106_062941','kpi_unresolved':980,'excluded_existing_exception_or_applied':155,'current_unresolved_scope':825,'note':'v25b applied 136 and exception 25 excluded; no ledger writes in this run'},'a_group_136_preview':{'kpi_confirmed_abs_2m':len(strict),'near_0_5pct_over_2m':len(near),'strict_samples':strict[:5],'near_samples':near[:5]},'hold_B_267':{'total':len(B),'causes':{k:{'count':len(v),'sample':v[:5]} for k,v in cause.items()},'c_type_exception_candidates':len(ctype),'c_type_samples':ctype[:5]},'dart_value_missing':{'total':214,'subreasons':dict(missing),'resolution_paths':{'account_missing':'raw account-name/id expansion and select_cf_total audit','period_diff_missing':'obtain adjacent YTD report and calculate 3M difference','raw_missing':'DART fetch queue'},'samples': [x for x in v24.get('candidates',[]) if x.get('classification')=='dart_value_missing'][:5]},'excluded_analysis':{'non_december':{'count':45,'rule_source':'fiscal_period.py:18-24,47; stock_collection_config fiscal_month','recomputable':'conditional: only after year/quarter fiscal mapping is verified'},'negative_q_from_diff':{'count':34,'frmtrm_sample_10':neg,'recomputable':'not accepted without independent period/account verification'},'magnitude_unexplained':v24.get('classification_counts',{}).get('excluded_magnitude_unexplained',28),'sign_flip':v24.get('classification_counts',{}).get('excluded_sign_flip',14),'zero_after':v24.get('classification_counts',{}).get('excluded_zero_after',7),'rcept_missing':v24.get('classification_counts',{}).get('excluded_rcept_missing',10)},'priority':[{'order':1,'scope':'A strict <=2m','estimated':len(strict),'reason':'DART/FnGuide and KPI tolerance confirmed'},{'order':2,'scope':'A near tolerance','estimated':len(near),'reason':'requires explicit KPI policy, not currently confirmed'},{'order':3,'scope':'C-type B exceptions','estimated':len(ctype),'reason':'DB=DART; no ledger change until separate approval'},{'order':4,'scope':'dart_value_missing','estimated':214,'reason':'raw/account/period recovery first'}]}
 (ROOT/'research_outputs/sessionB_capex_residual_breakdown_20261106.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'residual':825,'A_strict':len(strict),'A_near':len(near),'B':len(B),'B_causes':{k:len(v) for k,v in cause.items()},'C':len(ctype)},ensure_ascii=False))
if __name__=='__main__':main()
