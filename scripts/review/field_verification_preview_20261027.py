#!/usr/bin/env python3
import json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));OUT=ROOT/'research_outputs/field_verification_preview_20261027.json'
from db_compat import connect_primary_db
AREAS={'손익·재무상태':{'revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity'},'현금흐름':{'operating_cf','investing_cf','financing_cf'},'CapEx':{'capex'},'감가상각':{'depreciation','depreciation_amortization'}}
def main():
 c=connect_primary_db(readonly=True,timeout=600);fx={r[0] for r in c.execute("select stock_code from stock_collection_config where config_key='fs_quirk:reporting_currency'").fetchall()};reit={r[0] for r in c.execute("select stock_code from stock_collection_config where config_key='entity_category' and config_value='reit'").fetchall()};base=c.execute("select stock_code,year,quarter,report_type,field from financial_field_baseline where baseline_id='B20261009'").fetchall();run='field_verif_20261026_100522';vr={(r[0],r[1],r[2],r[3],r[4]):r for r in c.execute("select distinct on (stock_code,year,quarter,report_type,field) stock_code,year,quarter,report_type,field,db_value,fnguide_value from financial_field_verification where run_id=%s order by stock_code,year,quarter,report_type,field,verified_at desc nulls last",(run,)).fetchall()};m={r[0]:r for r in c.execute("select area,total_cells,confirmed,resolution_rate from data_quality_metrics_daily where run_id=%s and kpi_scope='일반·고정분모'",(run,)).fetchall()};out={'read_only':True,'source_run':run,'git_dirty':bool(subprocess.check_output(['git','-C',str(ROOT),'status','--porcelain'],text=True).strip()),'scenarios':{}}
 out['scenarios']['baseline_run']={a:{'total_cells':m[a][1],'confirmed':m[a][2],'confirm_rate':round(100*m[a][2]/m[a][1],4),'resolution_rate':m[a][3]} for a in AREAS}
 for sc in ('current_db','current_db_fx_1pct'):
  vals={a:[] for a in AREAS}
  for code,y,q,fs,field in base:
   if code in reit or (code,y,q,fs,field) not in vr:continue
   r=vr[(code,y,q,fs,field)];fg=r[6];table='cash_flow_data' if field in AREAS['현금흐름']|{'capex','depreciation'} else 'financial_data';rr=c.execute(f"select {field} from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(code,y,q,fs)).fetchone();db=rr[0] if rr else r[5];tol=max(2e6,abs(float(fg))*.01) if sc=='current_db_fx_1pct' and code in fx and fg is not None else 2e6;area=next(a for a,s in AREAS.items() if field in s);vals[area].append(fg is not None and db is not None and abs(float(db)-float(fg))<=tol)
  out['scenarios'][sc]={a:{'total_cells':len(v),'confirmed':sum(v),'confirm_rate':round(100*sum(v)/len(v),4) if v else None,'resolution_rate':round(100*sum(v)/len(v),4) if v else None,'fx_1pct_cells':sum(1 for code,y,q,fs,f in base if code in fx and code not in reit and f in fields) if sc=='current_db_fx_1pct' else 0} for a,fields in AREAS.items() for v in [vals[a]]}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
