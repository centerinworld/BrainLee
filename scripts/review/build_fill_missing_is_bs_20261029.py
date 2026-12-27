#!/usr/bin/env python3
import csv,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_norm,fin_truth
FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
def main():
 c=connect_primary_db(readonly=True,timeout=900);rows=[];stats=Counter();n1=set()
 try:
  import json as _j;n1={int(x['id']) for x in _j.loads((ROOT/'research_outputs/n1_parent_netincome_20281028_v3.json').read_text()).get('rows',[])}
 except Exception:pass
 ver=c.execute("SELECT stock_code,year,quarter,report_type,field,fnguide_value FROM financial_field_verification WHERE status='미확인(DB 없음)' AND fnguide_value IS NOT NULL AND field IN ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')").fetchall()
 for z in ver:
  code,y,q,fs,f,fg=str(z[0]),int(z[1]),int(z[2]),str(z[3]),str(z[4]),z[5];eff=fin_norm.effective_fs(code,y,fs);kind=fin_truth.financial_column_kind({'quarter':q,'is_annual':q==0},f);rawq=0 if kind in ('is_annual','bs_annual','is_derived_q4') else q
  raw=fin_norm.raw(code,y,rawq,eff,f);exp=fin_truth.expected_financial_fnguide_basis(code,y,q,eff,f,kind) if (f in ('revenue','operating_profit','net_income') and y>=2023) else raw
  if raw is None or fg is None:stats['no_raw']+=1;continue
  if abs(float(fg)-float(raw))>2_000_000:stats['raw_fnguide_mismatch']+=1;continue
  hit=c.execute(f'SELECT id,{f} FROM financial_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s',(code,y,q,fs)).fetchall();nulls=[int(x[0]) for x in hit if x[1] is None]
  rec={'table':'financial_data','stock_code':code,'year':y,'quarter':q,'fs':fs,'effective_fs':eff,'field':f,'kind':kind,'fnguide_value':fg,'raw_value':raw,'corrected_value':exp,'row_count':len(hit),'null_row_ids':nulls,'row_ids':[int(x[0]) for x in hit],'reason':'FG≈DART raw'}
  if nulls: rows.append(rec);stats['fill_candidate']+=len(nulls)
  elif not hit: rows.append(rec);stats['insert_candidate']+=1
 obj={'read_only':True,'db_writes':0,'cells_scanned':len(ver),'candidates':len(rows),'stats':dict(stats),'rows':rows,'measurement_impact_estimate':len(rows)}
 (ROOT/'research_outputs/fill_missing_is_bs_20261029.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
 with (ROOT/'research_outputs/fill_missing_is_bs_20261029.csv').open('w',newline='') as f:
  cols=list(rows[0]) if rows else ['stock_code'];w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
 print(json.dumps({'cells_scanned':len(ver),'candidates':len(rows),'stats':dict(stats)},ensure_ascii=False))
if __name__=='__main__':main()
