#!/usr/bin/env python3
import argparse,csv,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm,fin_truth
FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--existing-only',action='store_true');ap.add_argument('--allow-fg-none',action='store_true');a=ap.parse_args()
 c=connect_primary_db(readonly=True,timeout=900)
 if a.existing_only:
  keys=set()
  for code,y in c.execute("""SELECT q.stock_code,q.year FROM financial_data q
   WHERE q.report_type='OFS' AND q.year BETWEEN 2021 AND 2025 AND q.quarter IN (1,2,3)
   GROUP BY q.stock_code,q.year HAVING COUNT(DISTINCT q.quarter)=3
   AND NOT EXISTS (SELECT 1 FROM financial_data a WHERE a.stock_code=q.stock_code AND a.year=q.year
                   AND a.report_type='OFS' AND a.quarter=0 AND a.is_annual=true)
   ORDER BY q.stock_code,q.year""").fetchall():
   code=str(code);y=int(y)
   file_keys=[]
   for q in (0,1,2,3):
    by,bq=fin_norm.dart_key_for_fiscal(code,y,q);file_keys.append(ROOT.parent/'data_raw'/'dart_fnltt'/code/f'{by}_{bq}_OFS.json.gz')
   if all(p.exists() for p in file_keys):
    keys.update((code,y,q,'OFS') for q in (0,1,2,3))
  output=ROOT/'research_outputs/ofs_fill_candidates_existing_v2_20261030'
 else:
  m=json.loads((ROOT/'research_outputs/ofs_missing_keys_20261029.json').read_text());keys={(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['fs'])) for r in m.get('rows',[])};output=ROOT/'research_outputs/ofs_fill_candidates_20261030'
 ver={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])):r[5] for r in c.execute("SELECT stock_code,year,quarter,report_type,field,fnguide_value FROM financial_field_verification WHERE status='미확인(DB 없음)' AND report_type='OFS' AND fnguide_value IS NOT NULL AND field IN ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')").fetchall()};out=[];stats=Counter()
 for code,y,q,fs in keys:
  for f in FIELDS:
   fg=ver.get((code,y,q,fs,f));kind=fin_truth.financial_column_kind({'quarter':q,'is_annual':q==0},f);raw=fin_norm.raw(code,y,0 if kind in ('is_annual','bs_annual','is_derived_q4') else q,fs,f);exp=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,f,kind)
   if raw is None or exp is None: stats['expected_missing_'+('raw' if raw is None else 'policy')]+=1;continue
   if fg is None:
    if not a.allow_fg_none: stats['fnguide_mismatch_or_missing']+=1;continue
    fg_status='FG_NONE';stats['FG_NONE']+=1
   elif abs(float(fg)-float(exp))>2000000:
    stats['FG_MISMATCH']+=1;continue
   else:
    fg_status='FG_MATCH';stats['FG_MATCH']+=1
   hit=c.execute(f'SELECT id,{f} FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s',(code,y,q,fs)).fetchall();nulls=[int(x[0]) for x in hit if x[1] is None]
   rec={'stock_code':code,'year':y,'quarter':q,'fs':fs,'field':f,'kind':kind,'raw_value':raw,'expected_value':exp,'fnguide_value':fg,'fg_status':fg_status,'row_ids':[int(x[0]) for x in hit],'null_row_ids':nulls,'classification':'fill' if nulls else ('insert' if not hit else 'already_nonnull')};out.append(rec);stats[rec['classification']]+=1
 info_rows=[x for x in out if x['classification']=='already_nonnull']
 main_rows=[x for x in out if x['classification']!='already_nonnull']
 obj={'read_only':True,'db_writes':0,'allow_fg_none':a.allow_fg_none,'keys':len(keys),'groups':len({(x[0],x[1]) for x in keys}),'candidates':len(main_rows),'info_rows':info_rows,'stats':dict(stats),'rows':main_rows}
 output.with_suffix('.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
 with output.with_suffix('.csv').open('w',newline='') as f:
  cols=list(main_rows[0]) if main_rows else ['stock_code'];w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(main_rows)
 print(json.dumps({'keys':len(keys),'groups':len({(x[0],x[1]) for x in keys}),'candidates':len(main_rows),'info_rows':len(info_rows),'stats':dict(stats),'output':str(output.with_suffix('.json'))},ensure_ascii=False))
if __name__=='__main__':main()
