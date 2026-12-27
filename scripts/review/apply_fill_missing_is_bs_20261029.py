#!/usr/bin/env python3
import argparse,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];INPUT=ROOT/'research_outputs/fill_missing_is_bs_20261029.json'
def main():
 p=argparse.ArgumentParser();p.add_argument('--prepare',action='store_true');p.add_argument('--apply',action='store_true');a=p.parse_args()
 if a.prepare:
  src=json.loads(INPUT.read_text());rows=[x for x in src.get('rows',[]) if all(x.get(k) is not None for k in ('fnguide_value','raw_value','corrected_value')) and abs(float(x['corrected_value'])-float(x['raw_value']))<=2000000 and abs(float(x['fnguide_value'])-float(x['raw_value']))<=2000000]
  obj=dict(src);obj['rows']=rows;obj['approval_ref']='user_approved_20261029_fill_missing_168';out=ROOT/'research_outputs/fill_missing_is_bs_20261029_apply.json';out.write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n');print(json.dumps({'rows':len(rows),'excluded':len(src.get('rows',[]))-len(rows),'sha256':hashlib.sha256(out.read_bytes()).hexdigest()},ensure_ascii=False));return
 blob=INPUT.read_bytes();obj=json.loads(blob)
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','input_sha256':hashlib.sha256(blob).hexdigest(),'rows':len(obj.get('rows',[])),'db_writes':0,'status':'approval_required'},ensure_ascii=False))
 if a.apply: raise SystemExit('SEPARATE_APPROVAL_REQUIRED')
if __name__=='__main__':main()
