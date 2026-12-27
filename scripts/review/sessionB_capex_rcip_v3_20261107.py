"""B-49 full CapEx regression measurement using the corrected opt-in R-CIP helper."""
import gzip,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
import fin_truth
from scripts.review import sessionB_capex_v21_20261106 as v21
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'research_outputs/sessionB_capex_rcip_v3_20261107.json'
def load(p):
 try:return json.loads(gzip.decompress(Path(p).read_bytes()))
 except:return None
def fresh_rows(code,y,q,fs):
 if q==1:return [load(v21.path(code,y,q,fs))]
 if q in (2,3):return [load(v21.path(code,y,q,fs)),load(v21.path(code,y,q-1,fs))]
 if q==4:
  return [load(v21.path(code,y,0,fs)),load(v21.path(code,y,3,fs))]
 return [load(v21.path(code,y,0,fs))]
def base_and_rcip(code,y,q,fs):
 rs=fresh_rows(code,y,q,fs);rs=[r for r in rs if isinstance(r,list)]
 if not rs:return None,None,'raw_missing'
 if q==0:
  b=fin_truth.select_cf_total(rs[0],'capex')
  return (None if b is None else b.get('thstrm_amount')), (None if b is None else b.get('thstrm_amount')),'annual'
 if q==4:
  if len(rs)<2:return None,None,'q4_missing'
  a=fin_truth.select_cf_total(rs[0],'capex');q3=fin_truth.select_cf_total(rs[1],'capex')
  if not a or not q3:return None,None,'q4_missing'
  base=float(a.get('thstrm_amount'))-float(q3.get('thstrm_amount'))
  # D-6 CIP follows the same annual-minus-Q3 rule.
  rcrow=fin_truth.select_capex_with_cip_period(rs[0],rs[1],quarter=4)
  rc=None if not rcrow else float(rcrow.get('thstrm_amount'))
  return base,rc,'q4_d6'
 b=fin_truth.select_cf_total(rs[0],'capex');
 if b is None:return None,None,'account_missing'
 if q==1:rc=fin_truth.select_capex_with_cip_period(rs[0],None,quarter=1)
 elif len(rs)<2:return float(b.get('thstrm_amount')),None,'prior_missing'
 else:rc=fin_truth.select_capex_with_cip_period(rs[0],rs[1],quarter=q)
 if b is None:return None,None,'account_missing'
 base=float(b.get('thstrm_amount'))
 return base,None if rc is None else float(rc.get('thstrm_amount')),'quarter'
def close(a,b):return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def main():
 c=connect_primary_db(readonly=True,timeout=900); rows=c.execute("select stock_code,year,quarter,report_type,field,db_value,fnguide_value,status,compared_column from financial_field_verification where field='capex'").fetchall(); ex={tuple(r) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field='capex'").fetchall()};c.close()
 counts=Counter(); regress=[]; changed_exc=[]; details=[]; old_reg=2585
 for r in rows:
  code,y,q,fs,field,db,fg,status,compared_column=tuple(r); base,rc,kind=base_and_rcip(str(code),int(y),int(q),str(fs)); old_ok=bool(str(status).startswith('확정')); new_ok=close(rc,fg)
  if old_ok and not new_ok: cls='d_regression';regress.append({'key':[code,y,q,fs,field],'db':db,'fg':fg,'base':base,'rcip':rc,'kind':kind})
  elif not old_ok and new_ok: cls='a_confirmed'
  elif old_ok and new_ok: cls='c_confirmed_maintained'
  else: cls='b_unresolved'
  counts[cls]+=1
  key=(str(code),int(y),int(q),str(fs),str(field))
  if key in ex and base!=rc:changed_exc.append({'key':key,'base':base,'rcip':rc,'kind':kind})
  details.append({'key':key,'classification':cls,'base':base,'rcip':rc,'db':db,'fg':fg,'kind':kind,'compared_column':compared_column})
 cause=Counter(('sum_plus_cip' if x['kind']=='quarter' and x['rcip']!=x['base'] else x['kind']) for x in regress)
 out={'run_id':'B49-capex-rcip-v3-20261107','read_only':True,'db_writes':0,'helper':'fin_truth.select_capex_with_cip_period (5597ab1)','default_operating_path_off':True,'classification_counts':dict(counts),'classification_sum_assert':sum(counts.values())==len(rows),'regressions':regress,'regression_count':len(regress),'regression_causes':dict(cause),'exception_value_changes':changed_exc,'old_2585_crosscheck':{'old_count':old_reg,'newly_resolved_from_old':None,'reason':'old implementation did not persist per-cell comparison basis; new full scan is authoritative'},'all_rows':details,'fx_46_analysis':'deferred to separate FX artifact; row-missing 13 handoff retained','dry_run':{'planned_cells':0,'db_writes':0,'rollback':True}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
