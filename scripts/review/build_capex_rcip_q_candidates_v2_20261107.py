import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionB_capex_rcip_q_candidates_20261107.json'
OUT=ROOT/'research_outputs/sessionB_capex_rcip_q_candidates_v2_20261107.json'
DROP=('104040',2025,3,'OFS','capex_q')
def main():
 d=json.loads(SRC.read_text()); kept=[]; excluded=[]
 for r in d['candidates']:
  key=(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),str(r['field']))
  if key==DROP:
   excluded.append({'key':list(key),'reason':'KRW_ABS_TOLERANCE_GT_2000000','before':r.get('before'),'after':r.get('after'),'fnguide_value':r.get('fnguide_value'),'difference':abs(float(r['after'])-float(r['fnguide_value']))})
  else: kept.append(r)
 assert len(kept)==171 and len(excluded)==1
 h=hashlib.sha256(json.dumps(kept,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'run_id':'B67-capex-rcip-q-v2-20261107','read_only':True,'db_writes':0,'source':str(SRC),'candidates':kept,'excluded_outliers':excluded,'summary':{'candidate_hash':h,'candidate_count':len(kept),'tolerance':'KRW absolute 2,000,000; foreign 0.5%','fnguide_not_source':True},'dry_run':{'status':'pending','db_writes':0}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'candidate_count':len(kept),'excluded':len(excluded),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__':main()
