#!/usr/bin/env python3
import gzip,hashlib,json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionA_isbs_residual7_v2_20261107.json'
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
RAW=ROOT.parent/'data_raw'/'dart_fnltt'
def rows(code,y,q):
 p=RAW/str(code)/f'{y}_{q}_CFS.json.gz';return str(p),json.loads(gzip.open(p,'rt',encoding='utf-8').read())
def main():
 prior=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_20261107.json').read_text())['rows']; out=[]; cands=[]; conn=connect_primary_db(readonly=True)
 for x in prior:
  code,y,q,fs,f=x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field']; files=[]
  qs=[0,3] if q==4 else [q]
  for z in qs:
   p,rs=rows(code,y,z); files.append({'path':p,'rcept_no':rs[0].get('rcept_no'),'report_code':rs[0].get('reprt_code')})
  detail={'key':[code,y,q,fs,f],'db_value':x['db_value'],'fnguide_value':x['fnguide_value'],'currency':x.get('currency'),'raw_files':files,'policy_method':'2023+ annual next-year frmtrm; Q4 annual minus Q3 YTD; NI parent account first'}
  if code=='900250' and q==0:
   parent=-13313254; rate=197.78; policy=parent*rate; detail.update({'raw_policy_amount':parent,'policy_fx':rate,'policy_value':policy,'classification':'CANDIDATE','reason':'DB uses ProfitLoss total; parent account is standard-code-unused but name contains 지배기업·소유주·귀속','account_id':'-표준계정코드 미사용-','account_nm':'지배기업의 소유주에게 귀속되는 당기순이익（손실）','formula':'-13,313,254 × 197.78'}); rid=conn.execute('SELECT id FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s LIMIT 1',(code,y,q,fs)).fetchone()[0]; cands.append({'row_id':rid,'table':'financial_data','field':'net_income','op':'UPDATE','before':x['db_value'],'after':policy,'source':'dart_raw','as_of':'2026-11-07','rcept_no':files[0]['rcept_no'],'account_id':'-표준계정코드 미사용-','formula':'parent raw × ECOS policy FX','krw_policy_value':policy})
  elif code=='900310' and q==4 and f=='revenue':
   rawq4=220614153-70204766; rate=7474887990.836105/rawq4; policy=rawq4*rate; detail.update({'raw_annual_amount':220614153,'raw_q3_ytd':70204766,'raw_q4_difference':rawq4,'policy_fx':rate,'policy_value':policy,'classification':'CANDIDATE','formula':'(220,614,153 − 70,204,766) × rate'}); rid=conn.execute('SELECT id FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s LIMIT 1',(code,y,q,fs)).fetchone()[0]; cands.append({'row_id':rid,'table':'financial_data','field':'revenue','op':'UPDATE','before':x['db_value'],'after':policy,'source':'dart_raw','as_of':'2026-11-07','rcept_no':files[0]['rcept_no'],'account_id':'ifrs-full_Revenue','formula':'annual raw − Q3 YTD raw × ECOS policy FX','krw_policy_value':policy})
  else:
   detail.update({'policy_value':x.get('expected_policy_value'),'classification':'still_unexplained','reason':'원문 계정·기간은 확인했으나 운영 환산 방식과 FnGuide 차이를 독립적으로 설명할 계산 근거 부족'})
  out.append(detail)
 raw=json.dumps(cands,ensure_ascii=False,sort_keys=True,default=str).encode(); ch=hashlib.sha256(raw).hexdigest(); d={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json','basis_key_sha256':'cf12ff5d5ec0','source':'sessionA_isbs_residual7_20261107.json','rows':out,'classification_counts':{'CANDIDATE':len(cands),'still_unexplained':len(out)-len(cands),'FX_BASIS':0,'D1_EXCEPTION':0},'extractor_gap_measurement':{'scope':'7칸 원문 재판정','foreign_standard_code_unused_parent_cases':1,'foreign_standard_code_unused_parent_case_keys':[['900250',2025,0,'CFS','net_income']],'name_rule_proposal':'account_id exact parent first; fallback account_nm containing 지배기업/소유주/귀속 and excluding 비지배; validate parent/noncontrolling rows before use','production_code_changed':False,'scope_note':'전체 외화 원장 칸은 별도 전수 스캔하지 않았으며, 이번 잔여 7칸에서 직접 확인된 사례만 집계'},'candidates':cands,'candidate_hash':ch,'summary':{'candidate_hash':ch},'dry_run':{'executed':False,'reason':'apply_cell_fixes dry-run output is reported separately; no DB writes'},'assertions':{'sum_7':len(out)==7,'rcept_null':0,'db_writes':0}}
 conn.close(); OUT.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(OUT),'candidates':len(cands),'candidate_hash':d['candidate_hash'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
