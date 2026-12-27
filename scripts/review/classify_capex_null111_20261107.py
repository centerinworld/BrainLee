"""B-79 read-only classification of the 111 NULL CapEx residual cells."""
import gzip,json,hashlib,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth
from scripts.review import sessionB_capex_v21_20261106 as v21
OUT=ROOT/'research_outputs/sessionB_capex_null111_20261107.json';KEY=ROOT/'research_outputs/kpi_residual_keys_v4_20261107.json'
def load(p):
 try:return json.loads(gzip.decompress(Path(p).read_bytes()))
 except:return None
def calc(code,y,q,fs):
 def pick(qq): return load(v21.path(code,y,qq,fs))
 opts={'allow_component_id_reclassification':True,'allow_capitalized_borrowing_cost':True}
 if q==0:
  r=pick(0); x=fin_truth.select_cf_total(r,'capex',**opts) if r else None; return None if x is None else float(x['thstrm_amount']),'annual'
 if q==1:
  r=pick(1); x=fin_truth.select_capex_with_cip_period(r,[],quarter=1,allow_component_id_reclassification=True) if r else None
  if x is not None:
   # R-CAPINT is included for aggregate rows by selecting the enriched total.
   x=fin_truth.select_cf_total(r,'capex',**opts)
  return None if x is None else float(x['thstrm_amount']),'Q1 direct'
 if q in (2,3):
  cur,prev=pick(q),pick(q-1)
  a=fin_truth.select_cf_total(cur,'capex',**opts) if cur else None; b=fin_truth.select_cf_total(prev,'capex',**opts) if prev else None
  return (None if not a or not b else float(a['thstrm_amount'])-float(b['thstrm_amount'])),'YTD difference'
 if q==4:
  ann,q3=pick(0),pick(3); a=fin_truth.select_cf_total(ann,'capex',**opts) if ann else None; b=fin_truth.select_cf_total(q3,'capex',**opts) if q3 else None
  return (None if not a or not b else float(a['thstrm_amount'])-float(b['thstrm_amount'])),'Q4 D-6'
 return None,'unsupported'
def main():
 d=json.loads(KEY.read_text()); rows=[x for x in d['rows'] if x.get('area')=='CapEx' and x.get('db_value') is None]; assert len(rows)==111 and d['key_sha256'].startswith('78ce68a1866f')
 c=connect_primary_db(readonly=True,timeout=900); out=[];counts=Counter();
 for k in rows:
  code,y,q,fs=str(k['stock_code']),int(k['year']),int(k['quarter']),str(k['report_type']); vr=c.execute("select compared_column from financial_field_verification where stock_code=%s and year=%s and quarter=%s and report_type=%s and field='capex' limit 1",(code,y,q,fs)).fetchone(); target=vr[0] if vr and vr[0] else ('capex' if q==0 else 'capex_q'); rr=c.execute(f"select id,{target},data_source from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone(); val,rule=calc(code,y,q,fs)
  if rr is None: cls='row_missing'
  elif val is None: cls='raw_or_calculation_unavailable'
  elif k.get('fnguide_value') is not None and abs(val-float(k['fnguide_value']))<=max(2_000_000,abs(float(k['fnguide_value']))*.005): cls='candidate'
  else: cls='calculated_but_fnguide_disagree'
  raw_paths=[str(v21.path(code,y,qq,fs)) for qq in ([0,3] if q==4 else ([q,q-1] if q in (2,3) else [q]))]
  raw_paths=[p for p in raw_paths if Path(p).exists()]; account_ids=[]; rcepts=[]
  for rp in raw_paths:
   z=load(rp) or []
   rcepts += [x.get('rcept_no') for x in z if x.get('rcept_no')]
   account_ids += [x.get('account_id') for x in z if x.get('sj_div') in (None,'CF') and ('취득' in str(x.get('account_nm')) or '증가' in str(x.get('account_nm')))]
  counts[cls]+=1; rec={'table':'cash_flow_data','field':target,'key':[code,y,q,fs,target],'row_id':int(rr[0]) if rr else None,'before':rr[1] if rr else None,'after':val,'fnguide_value':k.get('fnguide_value'),'classification':cls,'period_rule':rule,'data_source':rr[2] if rr else None,'raw_paths':raw_paths,'rcept_nos':sorted(set(rcepts)),'rcept_no':rcepts[0] if rcepts else None,'account_ids':sorted(set(account_ids)),'source':'dart_capex_ppe_rcip','as_of':'2026-11-07'};out.append(rec)
 c.close();cand=[x for x in out if x['classification']=='candidate'];
 for x in cand:
  x.update({'op':'UPDATE'})
 h=hashlib.sha256(json.dumps(cand,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest();OUT.write_text(json.dumps({'run_id':'B79-capex-null111-20261107','read_only':True,'db_writes':0,'input_key_sha256':d['key_sha256'],'input_count':111,'counts':dict(counts),'sum_assert':sum(counts.values())==111,'candidate_count':len(cand),'candidate_hash':h,'summary':{'candidate_hash':h,'candidate_count':len(cand),'tolerance':'KRW 2,000,000; FX 0.5%','fnguide_not_source':True},'rows':out,'candidates':cand,'dry_run':{'status':'pending','db_writes':0}},ensure_ascii=False,indent=2)+'\n');print(json.dumps({'input':111,'counts':dict(counts),'candidate_count':len(cand),'hash':h},ensure_ascii=False))
if __name__=='__main__':main()
