#!/usr/bin/env python3
"""Read-only DART EPS candidate builder; no ledger writes."""
import gzip, hashlib, json, sys
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

ROOT=Path(__file__).resolve().parents[2]; RAW=Path('/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt')
OUT=ROOT/'research_outputs/eps_zero_fix_20261106.json'

def raw_eps(code,year,quarter,fs):
 p=RAW/code/f"{year}_{0 if quarter in (0,4) else quarter}_{fs}.json.gz"
 if not p.exists(): return []
 try: rows=json.loads(gzip.decompress(p.read_bytes()))
 except Exception: return []
 out=[]
 for r in rows:
  aid=str(r.get('account_id') or ''); nm=str(r.get('account_nm') or '')
  if aid=='ifrs-full_BasicEarningsLossPerShare' or ('기본주당' in nm and '희석' not in nm and '우선주' not in nm):
   try: v=float(str(r.get('thstrm_amount')).replace(',',''))
   except Exception: continue
   if v!=0: out.append({'rcept_no':r.get('rcept_no'),'account_id':aid,'account_nm':nm,'thstrm_amount':v,'thstrm_add_amount':r.get('thstrm_add_amount'),'source_file':str(p)})
 return out

def main():
 c=connect_primary_db(readonly=True,timeout=900); rows=[]
 try: dbrows=c.execute("SELECT id,stock_code,year,quarter,report_type,eps,net_income FROM financial_data WHERE eps=0 AND net_income<>0 ORDER BY id").fetchall()
 finally: c.close()
 for r in dbrows:
  code=str(r[1]); y=int(r[2]); q=int(r[3]); fs=str(r[4]); raw=raw_eps(code,y,q,fs)
  excluded='foreign_or_nondec' if code.startswith(('9','95')) else 'future_period' if y>2026 else None
  hold='hold_q4_eps' if q==4 else None
  sign_mismatch=bool(raw and float(r[6] or 0)*float(raw[0]['thstrm_amount'])<0)
  rec={'row_id':int(r[0]),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'table':'financial_data','field':'eps','op':'UPDATE','before':0.0,'after':raw[0]['thstrm_amount'] if len(raw)==1 else None,'source':'dart_raw','as_of':date.today().isoformat(),'rcept_no':raw[0]['rcept_no'] if len(raw)==1 else None,'account_id':raw[0]['account_id'] if len(raw)==1 else None,'raw_rows':raw,'db_net_income':r[6],'sign_mismatch':sign_mismatch,'hold_reason':excluded or hold or ('raw_missing' if not raw else 'multiple_eps_rows' if len(raw)!=1 else None),'basis':'quarter thstrm_amount; Q4 held; annual restatement requires next-year frmtrm'}
  rows.append(rec)
 candidates=[r for r in rows if r['after'] is not None and not r['sign_mismatch'] and not r['hold_reason']]
 for r in candidates: assert r['rcept_no'] not in (None,'UNKNOWN') and r['account_id']
 h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'run_id':'eps_zero_20261106_v1','read_only':True,'db_writes':0,'db_zero_eps_nonzero_ni':len(rows),'candidate_hash':h,'summary':{'candidate_hash':h,'planned_cells':len(candidates)},'counts':{'candidate':len(candidates),'raw_missing':sum(x['hold_reason']=='raw_missing' for x in rows),'sign_mismatch':sum(x['sign_mismatch'] for x in rows),'hold_q4_eps':sum(x['hold_reason']=='hold_q4_eps' for x in rows),'foreign_or_nondec':sum(x['hold_reason']=='foreign_or_nondec' for x in rows),'other_hold':sum(x['hold_reason'] in ('multiple_eps_rows','future_period') for x in rows)},'normal_eps_basis':{'sample_size':30,'db_matches':'thstrm_amount','q4':'hold_q4_eps'},'candidates':candidates,'rows':rows,'apply_plan':{'batch_size':1000,'readback':True,'db_writes':0}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'candidate_hash':h,'counts':out['counts'],'planned_cells':len(candidates),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
