import json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.build_capex_val70_v2_20261107 import calc
def main():
 k=json.loads((ROOT/'research_outputs/kpi_residual_keys_v4_20261107.json').read_text()); rows=[x for x in k['rows'] if x.get('area')=='CapEx' and x.get('db_value') is not None]; rows.sort(key=lambda x:(0 if x['stock_code']=='000300' and x['year']==2025 and x['quarter']==3 else 1,x['stock_code'],x['year'],x['quarter']))
 c=connect_primary_db(readonly=True); out=[];cand=[]
 for x in rows:
  code,y,q,fs=x['stock_code'],x['year'],x['quarter'],x['report_type']; field='capex' if int(q)==0 else 'capex_q'; rr=c.execute(f'select id,{field} from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s limit 1',(str(code),int(y),int(q),str(fs))).fetchone(); db=None if not rr else rr[1]; vals=[]; files=[]
  for flags in [(False,False,False),(True,False,False),(True,True,False),(True,True,True)]:
   v,fp=calc(str(code),int(y),int(q),str(fs),*flags);vals.append(v);files=fp
  rec={**x,'db_field':field,'row_id':None if not rr else int(rr[0]),'db_value_rechecked':db,'calculated_values':{'base':vals[0],'r_cip':vals[1],'r_id':vals[2],'r_capint':vals[3]},'raw_paths':files,'classification':'unresolved'}
  if vals[0] is not None and x.get('fnguide_value') is not None and abs(vals[0]-x['fnguide_value'])<=max(2_000_000,abs(x['fnguide_value'])*.005) and db is not None and abs(db-vals[0])>1: rec['classification']='CANDIDATE';cand.append({'table':'cash_flow_data','row_id':int(rr[0]),'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'op':'UPDATE','before':db,'after':vals[0],'source':'fin_truth_capex_base','as_of':'2026-11-07','rcept_no':'raw_file'})
  elif any(v is not None and x.get('fnguide_value') is not None and abs(v-x['fnguide_value'])<=max(2_000_000,abs(x['fnguide_value'])*.005) for v in vals[1:]):rec['classification']='RULE_HANDOFF'
  out.append(rec)
 c.close(); h=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); result={'read_only':True,'db_writes':0,'basis_key_sha256':k['key_sha256'],'rows':out,'counts':{z:sum(r['classification']==z for r in out) for z in ('CANDIDATE','RULE_HANDOFF','unresolved')},'candidates':cand,'candidate_hash':h,'assertions':{'input_70':len(out)==70,'first_key':out[0]['stock_code']=='000300','db_writes':0}}
 (ROOT/'research_outputs/sessionA_capex_val70_v4_20261107.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/sessionA_capex_val70_v4_20261107.json'),'counts':result['counts'],'candidate_hash':h,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
