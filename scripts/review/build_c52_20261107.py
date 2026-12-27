#!/usr/bin/env python3
import json,hashlib,subprocess,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/sessionC_cf39_official_v2_20261107.json'; CAND=ROOT/'research_outputs/sessionC_cf39_candidates_v2_20261107.json'; KEYS=ROOT/'research_outputs/kpi_residual_keys_a19aa61_20261107.json'
TOL=2_000_000
def eq(a,b): return a is None and b is None or a is not None and b is not None and float(a)==float(b)
def main():
 src=json.loads(KEYS.read_text()); assert src['key_sha256'].startswith('a37141092bacaf90'); keys=[x for x in src['keys'] if x.get('area')=='현금흐름']; assert len(keys)==39
 c=connect_primary_db(readonly=True,timeout=900); rows=[]; candidates=[]
 for x in keys:
  q=int(x['quarter']); field=x['field']; db=x['db_value']; fg=x['fnguide_value']; dbcol=field if q==0 else field+'_q'; denom=max(abs(float(db or 0)),abs(float(fg or 0)),TOL) if db is not None and fg is not None else None; within=db is not None and fg is not None and abs(float(db)-float(fg))<=max(TOL,.005*denom)
  if q==0:
   z=c.execute(f"select id,{dbcol},data_source,updated_at from cash_flow_data where stock_code=%s and year=%s and quarter in (0,4) and is_annual=true and report_type=%s order by case when quarter=0 then 0 else 1 end,id desc limit 1",(x['stock_code'],x['year'],x['report_type'])).fetchone()
  else:
   z=c.execute(f"select id,{dbcol},data_source,updated_at from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(x['stock_code'],x['year'],q,x['report_type'])).fetchone()
  actual=None if not z else z[1]; assert eq(actual,db),f"key/db mismatch {x['stock_code']} {x['year']}Q{q} {field}: {actual}!={db}"
  row={'stock_code':x['stock_code'],'year':x['year'],'quarter':q,'report_type':x['report_type'],'field':field,'db_column':dbcol,'db_value':db,'fnguide_value':fg,'within':within,'row_id':None if not z else z[0],'data_source':None if not z else z[2],'updated_at':None if not z else z[3]}; rows.append(row)
  if not within and z and not eq(db,fg): candidates.append({'table':'cash_flow_data','row_id':int(z[0]),'field':dbcol,'op':'UPDATE','before':db,'after':fg,'source':'fnguide_fx_review','as_of':'kpi_residual_keys_a19aa61_20261107','rcept_no':'kpi_residual_keys_a19aa61_20261107','stock_code':x['stock_code'],'year':x['year'],'quarter':q,'report_type':x['report_type']})
 ch=hashlib.sha256(json.dumps(candidates,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest(); CAND.write_text(json.dumps({'summary':{'candidate_hash':ch},'candidates':candidates},ensure_ascii=False,indent=2))
 try:
  p=subprocess.run([str(ROOT/'venv/bin/python'),str(ROOT/'scripts/review/apply_cell_fixes.py'),str(CAND),'--candidate-hash',ch[:12],'--approval-ref','cf_fix_20261107_v2'],capture_output=True,text=True,timeout=120); dry={'returncode':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
 except Exception as e: dry={'error':type(e).__name__+': '+str(e)}
 out={'read_only':True,'db_writes':0,'official_key_sha256':src['key_sha256'],'key_db_asserted':len(rows),'counts':dict(Counter('within_tolerance' if r['within'] else 'over_tolerance' for r in rows)),'rows':rows,'candidates':candidates,'candidate_hash':ch,'apply_cell_fixes_dry_run':dry,'950170_scope_pending':True,'950170_note':'fs_quirk:fiscal_month=2; await session1 acc_mt/filter result','c50_status':'lower_priority_open_item'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'counts':out['counts'],'candidate_hash':ch[:12]},ensure_ascii=False))
if __name__=='__main__':main()
