#!/usr/bin/env python3
"""Export a fixed-baseline key set without changing ledger tables."""
import argparse, csv, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--baseline-id',default='B20261009'); ap.add_argument('--group',choices=['cf','isbs'],required=True); ap.add_argument('--output',required=True); a=ap.parse_args()
    fields=('operating_cf','investing_cf','financing_cf') if a.group=='cf' else ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
    c=connect_primary_db(readonly=True,timeout=900)
    reit={r[0] for r in c.execute("SELECT stock_code FROM stock_collection_config WHERE (config_key='entity_category' AND config_value='reit') OR (config_key='fs_quirk:fiscal_period' AND config_value LIKE 'REIT%%') UNION SELECT stock_code FROM stock_universe WHERE stock_name LIKE '%%리츠%%'").fetchall()}
    rows=c.execute("SELECT stock_code,year,quarter,report_type,field FROM financial_field_baseline WHERE baseline_id=? AND field IN (%s) ORDER BY stock_code,year,quarter,report_type,field" % ','.join('?'*len(fields)), (a.baseline_id,*fields)).fetchall()
    rows=[r for r in rows if r[0] not in reit]
    Path(a.output).parent.mkdir(parents=True,exist_ok=True)
    with open(a.output,'w',newline='',encoding='utf-8') as f:
        w=csv.writer(f); w.writerow(['stock_code','year','quarter','report_type','field']); w.writerows(rows)
    print({'output':a.output,'baseline_id':a.baseline_id,'group':a.group,'rows':len(rows),'reit_excluded':len(reit)})
if __name__=='__main__': main()
