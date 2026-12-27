"""Remove the nine Naver=FnGuide cells from the D-1 exception plan."""
import json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; INP=ROOT/'research_outputs/sessionA_isbs_v7b_20261106.json'; V7=ROOT/'research_outputs/sessionA_isbs_v7_20261106.json'; OUT=ROOT/'research_outputs/sessionA_isbs_v7c_20261106.json'
DROP={('065690',2023,0,'CFS','revenue'),('065690',2023,0,'CFS','operating_profit'),('413630',2025,0,'CFS','revenue'),('413630',2025,4,'CFS','revenue'),('015590',2025,4,'CFS','revenue'),('008930',2025,4,'CFS','revenue'),('008930',2026,1,'CFS','revenue'),('175250',2023,0,'CFS','operating_profit'),('175250',2024,0,'CFS','revenue')}
def main():
 d=json.loads(INP.read_text()); v7={ (r['stock_code'],r['year'],r['quarter'],r['field']):r for r in json.loads(V7.read_text())['rows']}; kept=[]; excluded=[]
 for r in d['exceptions_dry_run']:
  k=(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'])
  if k in DROP:
   src=v7.get(k,{}); raw=src.get('raw_values',[]); fg=r.get('fnguide_value'); nv=r.get('naver_value'); matches=[z for z in raw if z.get('value') is not None and (abs(float(z['value'])-float(fg or 0))<=2_000_000 or abs(float(z['value'])-float(nv or 0))<=2_000_000)]
   excluded.append(dict(r,classification='external_agree_against_db',candidate_note={'raw_matches':matches,'note':'FnGuide·Naver 동시 일치; D-1 C형 예외 제외'})); continue
  kept.append(r)
 h=hashlib.sha256(json.dumps(kept,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); obj={'mode':'read_only_dry_run','db_writes':0,'source':str(INP.relative_to(ROOT)),'exceptions_dry_run':kept,'excluded_external_agree_against_db':excluded,'summary':{'old_exception_cells':len(d['exceptions_dry_run']),'excluded_cells':len(excluded),'exception_cells':len(kept),'counts':{'FNGUIDE_TOTAL_BASIS':sum(x['reason_code']=='FNGUIDE_TOTAL_BASIS' for x in kept),'FNGUIDE_ONLY_DIFF':sum(x['reason_code']=='FNGUIDE_ONLY_DIFF' for x in kept)},'exception_hash':h},'notes':['v7b 불변','9개 C형 제외','원장 쓰기 0']}; OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); print(json.dumps(obj['summary'],ensure_ascii=False))
if __name__=='__main__':main()
