import gzip,json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fin_truth
from scripts.review import sessionB_capex_v21_20261106 as v21
from db_compat import connect_primary_db
def load(code,y,q,fs):
 p=Path(v21.path(code,y,q,fs)); return (str(p),json.loads(gzip.decompress(p.read_bytes()))) if p.exists() else (str(p),None)
def calc(code,y,q,fs,rcip=False,rid=False,capint=False):
 files=[]
 if q==0: p,r=load(code,y,0,fs); files.append(p); a=None if r is None else fin_truth.select_cf_total(r,'capex',allow_cip_addon=rcip,allow_component_id_reclassification=rid,allow_capitalized_borrowing_cost=capint); return (None if not a else a.get('thstrm_amount')),files
 if q==4: pa,ra=load(code,y,0,fs); pq,rq=load(code,y,3,fs); files += [pa,pq];
 else: pa,ra=load(code,y,q,fs); files.append(pa); pq,rq=(None,None) if q==1 else load(code,y,q-1,fs); files += [] if q==1 else [pq]
 if ra is None or (q!=1 and rq is None): return None,files
 if q==4:
  aa=fin_truth.select_capex_with_cip_period(ra,[],quarter=1,allow_component_id_reclassification=rid) if rcip else fin_truth.select_cf_total(ra,'capex',allow_cip_addon=rcip,allow_component_id_reclassification=rid,allow_capitalized_borrowing_cost=capint)
  qq=fin_truth.select_capex_with_cip_period(rq,[],quarter=1,allow_component_id_reclassification=rid) if rcip else fin_truth.select_cf_total(rq,'capex',allow_cip_addon=rcip,allow_component_id_reclassification=rid,allow_capitalized_borrowing_cost=capint)
  return (None if not aa or not qq else float(aa.get('thstrm_amount'))-float(qq.get('thstrm_amount'))),files
 a=fin_truth.select_cf_total(ra,'capex',allow_cip_addon=rcip,allow_component_id_reclassification=rid,allow_capitalized_borrowing_cost=capint)
 if q==1:return (None if not a else a.get('thstrm_amount')),files
 b=fin_truth.select_cf_total(rq,'capex',allow_cip_addon=rcip,allow_component_id_reclassification=rid,allow_capitalized_borrowing_cost=capint)
 return (None if not a or not b else float(a.get('thstrm_amount'))-float(b.get('thstrm_amount'))),files
def main():
 k=json.loads((ROOT/'research_outputs/kpi_residual_keys_v4_20261107.json').read_text()); rows=[x for x in k['rows'] if x.get('area')=='CapEx' and x.get('db_value') is not None]; c=connect_primary_db(readonly=True); out=[]; candidates=[]
 for x in rows:
  code,y,q,fs=x['stock_code'],x['year'],x['quarter'],x['report_type']; vals=[]; files=[]
  for flags in [(False,False,False),(True,False,False),(True,True,False),(True,True,True)]:
   v,fp=calc(str(code),int(y),int(q),str(fs),*flags); vals.append(v); files=fp
  rid=c.execute("select id from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s limit 1",(str(code),int(y),int(q),str(fs))).fetchone(); rec={**x,'values':{'base':vals[0],'r_cip':vals[1],'r_cip_r_id':vals[2],'r_cip_r_id_r_capint':vals[3]},'raw_files':files,'row_id':None if not rid else int(rid[0]),'classification':'unresolved'}
  if vals[0] is not None and x.get('fnguide_value') is not None and abs(vals[0]-x['fnguide_value'])<=max(2_000_000,abs(x['fnguide_value'])*.005) and (x['db_value'] is None or abs(x['db_value']-vals[0])>1) and rec['row_id'] is not None:
   rec['classification']='CANDIDATE'; rcept=[]
   for fp in files:
    try: rcept.extend([z.get('rcept_no') for z in json.loads(gzip.decompress(Path(fp).read_bytes())) if z.get('rcept_no')])
    except Exception: pass
   candidates.append({'table':'cash_flow_data','row_id':rec['row_id'],'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':'capex','op':'UPDATE','before':x['db_value'],'after':vals[0],'source':'fin_truth_capex_base','as_of':'2026-11-07','raw_paths':files,'rcept_no':rcept[0] if rcept else 'UNKNOWN'})
  elif rec['row_id'] is None and vals[0] is not None: rec['classification']='ROW_MISSING'
  elif any(v is not None and x.get('fnguide_value') is not None and abs(v-x['fnguide_value'])<=max(2_000_000,abs(x['fnguide_value'])*.005) for v in vals[1:]): rec['classification']='RULE_HANDOFF'
  out.append(rec)
 c.close(); h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); result={'read_only':True,'db_writes':0,'basis_key_sha256':k['key_sha256'],'rows':out,'counts':{z:sum(r['classification']==z for r in out) for z in ('CANDIDATE','D1','RULE_HANDOFF','unresolved')},'candidates':candidates,'candidate_hash':h,'dry_runs':{'fix':{'executed':False if not candidates else 'prepare_only'},'d1':{'executed':False}},'assertions':{'input_70':len(out)==70,'db_writes':0}}
 (ROOT/'research_outputs/sessionA_capex_val70_v2_20261107.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/sessionA_capex_val70_v2_20261107.json'),'counts':result['counts'],'candidate_hash':h,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
