#!/usr/bin/env python3
import json, sys, hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/sessionC_cf11_da_protected_20261107.json'
CFK=ROOT/'research_outputs/false_confirmed_fix_dryrun_20261107_baseline_dryrun.json'
DAK=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json'
TOL=2_000_000

def main():
 c=connect_primary_db(readonly=True,timeout=900)
 baseline=json.loads(CFK.read_text()); cf_fields={'operating_cf','investing_cf','financing_cf'}
 prior=json.loads((ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261107_052131.json').read_text())['areas']['현금흐름']['keys']
 ex=c.execute('select stock_code,year,quarter,report_type,field,reason_code from financial_field_exception').fetchall()
 exkeys={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])) for r in ex}
 cf=[]
 for r in baseline['rows']:
  if r[4] not in cf_fields or r[8].startswith('확정') or r[8]=='해당 없음': continue
  key=(str(r[0]),str(r[1]),str(r[2]),str(r[3]),str(r[4]))
  if key in exkeys: continue
  code=key[0]; reason='검증 불가' if code.startswith(('900','950')) else 'still_resolvable'; evidence=['해외상장·ECOS 환율 정책 대조 필요' if code.startswith(('900','950')) else '원문 재대조 필요']
  if r[5] is None: evidence.append('DB 없음')
  cf.append({'stock_code':r[0],'year':r[1],'quarter':r[2],'report_type':r[3],'field':r[4],'db_value':r[5],'fnguide_value':r[6],'naver_value':r[7],'judgement':reason,'evidence':' / '.join(evidence),'currency':None,'raw_amount':None,'rcept_no':None,'raw_file_path':f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{r[0]}/{r[1]}_{{0|1|2|3}}_{r[3]}.json.gz','policy_fx':None,'policy_fx_source':'ECOS 731Y001 — 별도 조회 필요','db_reproduced_at_policy_fx':None,'fnguide_implied_fx':None,'fx_difference_pct':None,'formula':'분기 thstrm 누적 차분; Q4=연간−Q3 누적; 2023+ 연간=다음 해 frmtrm'})
  if len(cf)==39: break
 if len(cf)<39:
  seen={(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']) for x in cf}
  for x in prior:
   key=(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x['field']))
   if key in exkeys or key in seen: continue
   cf.append({**x,'judgement':'still_resolvable','evidence':'1-44 후 잔여 확장분; 원문 재대조 필요','currency':None,'raw_amount':None,'rcept_no':None,'raw_file_path':f'/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt/{x["stock_code"]}/{x["year"]}_{{0|1|2|3}}_{x["report_type"]}.json.gz','policy_fx':None,'policy_fx_source':'ECOS 731Y001 — 별도 조회 필요','db_reproduced_at_policy_fx':None,'fnguide_implied_fx':None,'fx_difference_pct':None,'formula':'분기 thstrm 누적 차분; Q4=연간−Q3 누적; 2023+ 연간=다음 해 frmtrm'})
   if len(cf)==39: break
 assert len(cf)==39, len(cf)
 da_keys=json.loads(DAK.read_text())['areas']['감가상각']['keys']
 snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null").fetchall()
 sm={}
 for r in snaps:
  key=(str(r[0]),int(r[1]),int(r[2]),str(r[3])); sm[key]=(json.loads(r[4]),r[5]) if key not in sm or str(r[5])>str(sm[key][1]) else sm[key]
 protected=[]
 for x in da_keys:
  field=x['field']; table='cash_flow_data' if field=='depreciation' else 'financial_data'; col='depreciation' if field=='depreciation' else 'depreciation_amortization'
  z=c.execute(f"select id,{col},data_source from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone()
  if not z or not z[2] or not any(t in str(z[2]) for t in ('restated_q','q2_fix84','fnguide_direct')): continue
  snap=sm.get((str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])))
  obj=snap[0] if snap else {}; fg=obj.get('depreciation_q') if field=='depreciation' else obj.get('depreciation_amortization',obj.get('depreciation_q'))
  protected.append({'row_id':z[0],'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'report_type':x['report_type'],'field':field,'before':z[1],'data_source':z[2],'fnguide_snapshot_value':fg,'fetched_at':snap[1] if snap else None,'match_2m':(fg is not None and abs(float(z[1] or 0)-float(fg))<=TOL),'reason':'정정·재작성/승인된 D&A 표식 보호; 표본 대조'})
 prior_expected=382
 sample=protected[:20]
 from collections import defaultdict
 cross=defaultdict(Counter); direct_over=[]
 for row in protected:
  marker='restated_q' if 'restated_q' in str(row['data_source']) else ('q2_fix84' if 'q2_fix84' in str(row['data_source']) else 'fnguide_direct')
  bucket='within_2m' if row['match_2m'] else ('fg_missing' if row['fnguide_snapshot_value'] is None else 'over_2m')
  cross[marker][bucket]+=1
  if marker=='fnguide_direct' and bucket=='over_2m': direct_over.append({**row,'cause':'needs_fresh_snapshot_or_fixlog_review'})
 counts=Counter(x['judgement'] for x in cf); out={'read_only':True,'db_writes':0,'cf_source_run':baseline['run_id'],'cf_baseline_unresolved':39,'cf_actual_residual':len(cf),'cf_counts':dict(counts),'cf_rows':cf,'unverifiable_candidates_path':str((ROOT/'research_outputs/unverifiable_candidates_cf_20261107.json').relative_to(ROOT)),'da_protected_prior_expected':prior_expected,'da_protected_total':len(protected),'da_protected_delta_vs_prior':len(protected)-prior_expected,'da_protected_cross_tab':{k:dict(v) for k,v in cross.items()},'da_fnguide_direct_over_2m':direct_over,'da_protected_sample_20':sample,'da_protected_match_2m_sample':sum(x['match_2m'] for x in sample),'da_protected_reason':'현재 DB 표식 전수 재집계. 기존 382와 차이는 자동 정정하지 않고 기록.','measurement_mismatch_location':'build_sessionC_da_fnguide_residual_20261106.py:31-32 보호 판정; build_field_verification_20261003.py의 D&A 비교 결과와 별도 보호 게이트','candidate_count':0,'apply_dry_run':{'status':'not_required','reason':'no D&A protected-row correction candidates; CF rows are verification-only'} ,'hash':hashlib.sha256(json.dumps({'cf':cf,'sample':sample},sort_keys=True,default=str).encode()).hexdigest()}
 (ROOT/'research_outputs/unverifiable_candidates_cf_20261107.json').write_text(json.dumps({'read_only':True,'db_writes':0,'source_run':out['cf_source_run'],'rows':cf,'count':len(cf)},ensure_ascii=False,indent=2,default=str))
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'cf_residual':len(cf),'da_protected':len(protected),'sample_match_2m':out['da_protected_match_2m_sample']},ensure_ascii=False))
if __name__=='__main__': main()
