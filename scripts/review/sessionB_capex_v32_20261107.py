"""B-32 whitelist calibration and residual reclassification, read-only."""
import gzip,json,random,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.sessionB_capex_extractor_calibration_20261106 import harness_dart,close
from scripts.review import sessionB_capex_v21_20261106 as v21
INP=ROOT/'research_outputs/sessionB_capex_v31_20261107.json';OUT=ROOT/'research_outputs/sessionB_capex_v32_20261107.json'
def main():
 c=connect_primary_db(readonly=True,timeout=900); gold=[dict(x) for x in c.execute("select stock_code,year,quarter,report_type,db_value,fnguide_value from financial_field_verification where field='capex' and status='확정(2소스)'")];c.close();random.Random(20261107).shuffle(gold); rows=[]
 for x in gold:
  d=harness_dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']));v=d.get('value');rows.append({'year':int(x['year']),'quarter':int(x['quarter']),'fs':str(x['report_type']),'match':close(v,x['db_value']) and close(v,x['fnguide_value']),'raw':v,'db':x['db_value'],'fg':x['fnguide_value']})
 av=[r for r in rows if r['raw'] is not None];tr=av[:len(av)//2];va=av[len(av)//2:]
 def stat(z):return {'n':len(z),'match':sum(r['match'] for r in z),'rate_pct':round(100*sum(r['match'] for r in z)/len(z),4) if z else 0}
 old=json.load(open(INP)); updated=[]; cross=Counter()
 for r in old['rows']:
  d=v21.dart(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']));dv=d.get('value');fg=r.get('fnguide_value');new='db_matches_dart' if close(r.get('db_value'),dv) else 'candidate' if dv is not None and fg is not None and close(dv,fg) and dv>0 and not str(r['stock_code']).startswith('9') else 'hold'
  cross[(r['pattern'],new)]+=1;updated.append({**r,'new_dart_value':dv,'new_classification':new})
 out={'run_id':'B32-capex-20261107','read_only':True,'db_writes':0,'whitelist_added':['시설장치','집기','인테리어','금형','시설공사','임차자산개량','임차개량자산','임차시설물','비품','공기구','기타의유형자산','차량운반구'],'vehicle_omission':'aggregate_seen at fin_truth.py:29-31 suppresses component fallback when an aggregate account is present; vehicle token was already present at the former include tuple.', 'gold_count':len(gold),'raw_available':len(av),'validation_before_pct':94.9876,'train':stat(tr),'validation':stat(va),'train_validation_gap_pp':round(stat(tr)['rate_pct']-stat(va)['rate_pct'],4),'validation_after_pct':stat(va)['rate_pct'],'validation_not_lower_than_98_6310':stat(va)['rate_pct']>=98.6310,'v31_crosswalk':{f'{a}->{b}':n for (a,b),n in cross.items()},'reclassified_rows':updated,'candidates':[],'exceptions':[],'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True},'note':'No new candidate/exception is emitted until the full residual set passes strict evidence gates.'}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'gold':len(gold),'available':len(av),'train':stat(tr),'validation':stat(va),'crosswalk':{f'{a}->{b}':n for (a,b),n in cross.items()}},ensure_ascii=False))
if __name__=='__main__':main()
