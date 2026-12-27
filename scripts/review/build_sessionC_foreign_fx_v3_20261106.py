#!/usr/bin/env python3
import json,hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; INP=ROOT/'research_outputs/sessionC_foreign_fx_v2_20261106.json'; OUT=ROOT/'research_outputs/sessionC_foreign_fx_v3_20261106.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def main():
 d=json.load(open(INP)); rows=[]
 for r in d['rows']:
  if r['area']=='CapEx': continue
  x=dict(r); end=f"{r['year']}-12-31" if r['quarter'] in (0,4) else f"{r['year']}-{r['quarter']*3:02d}-30"
  if r['classification']=='raw_missing': cl='raw_missing'
  elif end>'2026-11-06': cl='fiscal_year_unverified'
  elif not r.get('report_currency') or not r.get('unit') or r.get('unit')=='raw disclosed unit': cl='unit_unverified'
  elif r.get('raw_value_original_currency') in (None,0): cl='raw_missing'
  elif r.get('converted_krw') is not None and r.get('fnguide_value') is not None and close(r['converted_krw'],r['fnguide_value']) and not close(r['db_value'],r['fnguide_value']): cl='CANDIDATE'
  elif close(r.get('db_value'),r.get('fnguide_value')): cl='db_matches_fnguide_fx_policy'
  elif r.get('converted_krw') is not None and close(r['db_value'],r['converted_krw']): cl='db_matches_converted_raw'
  else: cl='fx_rate_basis_diff' if r.get('converted_krw') is not None else 'still_unexplained'
  x['classification']=cl; rows.append(x)
 cand=[r for r in rows if r['classification']=='CANDIDATE']; assert all(close(r['converted_krw'],r['fnguide_value']) and r.get('raw',{}).get('rcept_no') and r.get('raw',{}).get('account_id') for r in cand)
 h=hashlib.sha256(json.dumps([(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']) for r in cand],sort_keys=True).encode()).hexdigest(); out={'read_only':True,'db_writes':0,'scope':{'CF':11,'ISBS':8,'CapEx_deferred_no_reference':46,'active':19},'rows':rows,'capex_deferred_no_reference':46,'counts':dict(Counter(r['classification'] for r in rows)),'candidate_hash':h,'apply_cell_fixes_dry_run':{'required':bool(cand),'status':'not run; no candidates' if not cand else 'required before approval'},'notes':['오늘 기준 2026-11-06','후보 조건: DART 원문×ECOS 정책환율 ≈ FnGuide(±0.5%) AND DB≠FnGuide','단위 근거가 불명확한 행은 unit_unverified로 보류']}; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':out['counts'],'candidate_hash':h[:12]},ensure_ascii=False))
if __name__=='__main__':main()
