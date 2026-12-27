"""B-80: remove negative candidates and emit the nine-cell NULL-fill plan."""
import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review.capex_candidate_guards import validate_capex_candidate
SRC=ROOT/'research_outputs/sessionB_capex_null111_20261107.json';OUT=ROOT/'research_outputs/sessionB_capex_null111_v2_20261107.json'
def main():
 d=json.loads(SRC.read_text()); excluded=[];cand=[]
 for x in d['candidates']:
  k=tuple(x['key'][:4])
  if k in {('076610',2025,4,'OFS'),('383800',2025,3,'CFS')}:
   excluded.append({'key':list(k),'after':x['after'],'fnguide_value':x['fnguide_value'],'reason':'negative_q_from_diff'});continue
  validate_capex_candidate(x['before'],x['after'],x['fnguide_value'],is_fx=False);cand.append(x)
 assert len(cand)==9 and len(excluded)==2
 h=hashlib.sha256(json.dumps(cand,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
 OUT.write_text(json.dumps({'run_id':'B80-capex-null111-v2-20261107','read_only':True,'db_writes':0,'candidate_count':9,'candidate_hash':h,'summary':{'candidate_hash':h,'candidate_count':9,'tolerance':'KRW 2,000,000; FX 0.5%','fnguide_not_source':True},'candidates':cand,'excluded_negative':excluded,'dry_run':{'status':'pending','db_writes':0},'negative_analysis':{'076610_2025_Q4_OFS':'Q3 누적이 연간을 초과한 D-6 음수; 정정공시·기간 재검토 필요','383800_2025_Q3_CFS':'누적 차분 음수; FnGuide 양수는 3개월 기준 원문/기간 매핑 재검토 대상'},'new_keys_and_29_disagree':'see B79 source artifact'},ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidate_count':9,'excluded_negative':2,'hash':h},ensure_ascii=False))
if __name__=='__main__':main()
