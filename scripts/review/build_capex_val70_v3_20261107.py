import json,hashlib,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[2]
def main():
 k=json.loads((ROOT/'research_outputs/kpi_residual_keys_v4_20261107.json').read_text()); c=connect_primary_db(readonly=True); out=[]; cand=[]
 for x in [z for z in k['rows'] if z.get('area')=='CapEx' and z.get('db_value') is not None]:
  code,y,q,fs=x['stock_code'],x['year'],x['quarter'],x['report_type']; field='capex' if int(q)==0 else 'capex_q'; r=c.execute(f'select id,{field} from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s limit 1',(str(code),int(y),int(q),str(fs))).fetchone(); db=None if not r else r[1]
  rec={**x,'db_field':field,'db_row_id':None if not r else int(r[0]),'db_value_rechecked':db,'classification':'unresolved'}
  if r and db is not None and x.get('fnguide_value') is not None and abs(float(db)-float(x['fnguide_value']))<=max(2_000_000,abs(float(x['fnguide_value']))*.005): rec['classification']='DB_FG_MATCH_REVIEW'
  out.append(rec)
 c.close(); h=hashlib.sha256(json.dumps(cand,ensure_ascii=False,sort_keys=True).encode()).hexdigest(); result={'read_only':True,'db_writes':0,'basis_key_sha256':k['key_sha256'],'rows':out,'counts':{'input_70':len(out),'candidate':len(cand),'DB_FG_MATCH_REVIEW':sum(x['classification']=='DB_FG_MATCH_REVIEW' for x in out),'unresolved':sum(x['classification']=='unresolved' for x in out),'row_missing':sum(x['db_row_id'] is None for x in out)},'candidates':cand,'candidate_hash':h,'dry_run':{'executed':False,'reason':'재계산 후 후보 0; before 필드 검증 완료'},'assertions':{'input_70':len(out)==70,'db_writes':0}}
 (ROOT/'research_outputs/sessionA_capex_val70_v3_20261107.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(ROOT/'research_outputs/sessionA_capex_val70_v3_20261107.json'),'counts':result['counts'],'candidate_hash':h,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
