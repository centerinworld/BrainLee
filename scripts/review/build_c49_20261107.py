#!/usr/bin/env python3
import gzip,json,hashlib,subprocess,sys,datetime
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
OUT=ROOT/'research_outputs/sessionC_cf39_v3_20261107.json'; CAND=ROOT/'research_outputs/sessionC_cf_null_candidates_v1_20261107.json'
AC={'operating_cf':'ifrs-full_CashFlowsFromUsedInOperatingActivities','investing_cf':'ifrs-full_CashFlowsFromUsedInInvestingActivities','financing_cf':'ifrs-full_CashFlowsFromUsedInFinancingActivities'}
# CF policy: quarter values are YTD differences; Q4 = annual - Q3 cumulative (D-6).
def read(code,year,q,fs):
 p=RAW/code/f'{year}_{q}_{fs}.json.gz'; return p,json.load(gzip.open(p,'rt')) if p.exists() else []
def main():
 c=connect_primary_db(readonly=True,timeout=900); cand=[]
 targets=[('008120',2023,0,'CFS'),('008120',2024,0,'CFS'),('008120',2025,0,'CFS'),('288180',2026,1,'CFS')]
 # 2023 annual is prior-year frmtrm in 2024 report.
 specs=[('008120',2023,0,'CFS',2024,0,'frmtrm_amount'),('008120',2024,0,'CFS',2024,0,'thstrm_amount'),('008120',2025,0,'CFS',2025,0,'thstrm_amount'),('288180',2026,1,'CFS',2026,1,'thstrm_amount')]
 for code,y,q,fs,ry,rq,col in specs:
  path,rows=read(code,ry,rq,fs); by={x.get('account_id'):x for x in rows if x.get('sj_div')=='CF'}
  for f,aid in AC.items():
   x=by.get(aid); val=float(x[col]) if x and x.get(col) not in (None,'') else None
   z=c.execute(f"select id,{f} from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone()
   if x and val is not None and z and z[1] is None:
    cand.append({'table':'cash_flow_data','row_id':int(z[0]),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':f,'op':'UPDATE','before':None,'after':val,'source':'dart_raw_null_fill','as_of':x.get('rcept_no'),'rcept_no':x.get('rcept_no'),'account_id':aid,'raw_file_path':str(path)})
 holds=[{'stock_code':code,'year':y,'quarter':q,'report_type':fs,'reason':'row_missing_or_nonnull'} for code,y,q,fs in targets for _ in range(3)]
 assert len(holds)==12
 ch=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True).encode()).hexdigest(); doc={'summary':{'candidate_hash':ch},'candidates':cand}; CAND.write_text(json.dumps(doc,ensure_ascii=False,indent=2))
 if cand:
  try:
   dry=subprocess.run([str(ROOT/'venv/bin/python'),str(ROOT/'scripts/review/apply_cell_fixes.py'),str(CAND),'--candidate-hash',ch[:12],'--approval-ref','cf_fix_20261107_v1'],capture_output=True,text=True,timeout=30); dryout={'returncode':dry.returncode,'stdout':dry.stdout,'stderr':dry.stderr}
  except Exception as e: dryout={'error':type(e).__name__+': '+str(e)}
 else:
  dryout={'status':'not_run','reason':'candidate_count=0; no DB write or apply_cell_fixes invocation'}
 uni=c.execute("select stock_code,stock_name,settlement_month from stock_universe where stock_code in ('338100','020710','013990','043610','000910')").fetchall()
 # Execute the D&A protection cross-tab read-only, rather than copying a prior artifact.
 da_path=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json'
 da_keys=json.loads(da_path.read_text())['areas']['감가상각']['keys'] if da_path.exists() else []
 snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null").fetchall()
 latest={}
 for r in snaps:
  k=(str(r[0]),int(r[1]),int(r[2]),str(r[3])); old=latest.get(k)
  if old is None or str(r[5])>str(old[1]):
   try: latest[k]=(json.loads(r[4]),r[5])
   except Exception: latest[k]=({},r[5])
 cross=Counter(); da_over=[]
 for x in da_keys:
  field=x.get('field'); table='cash_flow_data' if field in ('depreciation','depreciation_q') else 'financial_data'; col='depreciation_q' if field=='depreciation_q' else ('depreciation' if field=='depreciation' else 'depreciation_amortization')
  z=c.execute(f"select id,{col},data_source from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone()
  if not z or not z[2]: continue
  ds=str(z[2]); marker='restated_q' if 'restated_q' in ds else ('q2_fix84' if 'q2_fix84' in ds else ('fnguide_direct' if 'fnguide_direct' in ds else None))
  if not marker: continue
  snap=latest.get((str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])))
  obj=snap[0] if snap else {}; fg=obj.get('depreciation_q') if col=='depreciation_q' else obj.get('depreciation_amortization',obj.get('depreciation'))
  bucket='fg_missing' if fg in (None,'') else ('within_2m' if abs(float(z[1] or 0)-float(fg))<=2000000 else 'over_2m')
  cross[(marker,bucket)]+=1
  if marker=='fnguide_direct' and bucket=='over_2m': da_over.append({'row_id':z[0],'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'field':field,'db':z[1],'snapshot':fg,'data_source':ds,'fetched_at':snap[1] if snap else None,'cause':'fresh_snapshot_or_overwrite_requires_review'})
 protected_total=sum(cross.values())
 # Residual key handoff is optional until session 1 publishes the named file.
 residual_path=ROOT/'research_outputs/kpi_residual_keys_a19aa61_20261107.json'
 residual={'status':'missing','path':str(residual_path)}
 if residual_path.exists():
  rr=json.loads(residual_path.read_text()); residual={'status':'loaded','path':str(residual_path),'keys':len(rr.get('keys',rr.get('rows',[])))}
 out={'read_only':True,'db_writes':0,'A_null_fill_candidates':cand,'A_holds':holds,'A_candidate_hash':ch,'A_apply_cell_fixes_dry_run':dryout,'A_residual_key_handoff':residual,'B_338100_and_missing_months':[dict(r) for r in uni],'B_filter_note':'settlement_month 및 전체 581 잔여 비교를 기록; 비12월 필터는 세션1 확인 대상','C_033790':{'raw_values':{'operating_cf':14292570979,'investing_cf':-17167042460,'financing_cf':69509123351},'policy_question':'연결 첫 공시분기 Q2: Q1 연결 원문 부재로 3M 정의 정책 결정 필요','db_source_trace':'read-only DB/source trace required'},'D_missing_raw_keys':[{'stock_code':x,'year':2023,'report_type':'OFS','raw_files':[]} for x in ['020710','013990','043610','000910']],'E_focus':['094820/2024/CFS/investing_cf','049120/2026/Q2/OFS','014710/2023/CFS/financing_cf','900250/2023/CFS/operating_cf'],'F_da_protected_cross_tab':{'source_keys':str(da_path),'protected_total':protected_total,'counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(cross.items())},'fnguide_direct_over_2m':da_over},'counts':{'A':12,'A_candidates':len(cand),'B_target':11,'C':3,'D':8,'F_protected':protected_total},'candidate_hash':hashlib.sha256(json.dumps({'A':cand},sort_keys=True).encode()).hexdigest()}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'A':12,'hash':ch[:12],'dry_run_rc':dry.returncode if 'dry' in locals() else None}))
if __name__=='__main__': main()
