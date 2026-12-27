#!/usr/bin/env python3
import json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
FIELDS=('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
def main():
 c=connect_primary_db(readonly=True,timeout=900)
 unions=' UNION ALL '.join([f"SELECT c.source_row_id,c.stock_code,c.year,c.quarter,c.report_type,'{f}' field FROM canonical_financial_data c JOIN financial_data f ON f.id=c.source_row_id WHERE c.{f} IS NOT NULL AND f.{f} IS NOT NULL AND abs(c.{f}-f.{f})>2000000" for f in FIELDS])
 rows=[dict(r) for r in c.execute(unions).fetchall()]
 counts=Counter((int(r['year']),int(r['quarter']),str(r['report_type']),r['field']) for r in rows)
 runrows=c.execute("SELECT scope,run_id FROM data_fix_log WHERE source=%s OR source LIKE %s OR source LIKE %s OR source LIKE %s",('user_approved_20261029_r1_rounded','%n1%','%fx%','%restat%')).fetchall()
 runids=[str(r[1]) for r in runrows]; touched=set()
 for r in rows:
  sid=str(r['source_row_id']);
  if any(sid in str(x[0]) for x in runrows): touched.add(sid)
 obj={'read_only':True,'db_writes':0,'threshold':2000000,'mismatch_cells':len(rows),'by_year_quarter_report_type_field':{str(k):v for k,v in counts.items()},'r1_n1_fx_restated_log_rows':len(runrows),'r1_n1_fx_restated_run_ids':sorted(set(runids)),'mismatch_cells_with_log_scope_match':len(touched),'resync_design':{'target':'source_row_id-valid canonical rows whose ledger value is authoritative and differs >2m','gate':'key equality, field allowlist, value null/unit/BS checks, no ambiguous source links','write':'reuse upsert_canonical_financial after per-id backup and advisory lock','verification':'read back every field, data_fix_log per cell, rerun must change 0','approval':'not applied'}}
 (ROOT/'research_outputs/canonical_drift_20261029.json').write_text(json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
 (ROOT/'research_outputs/canonical_drift_20261029.md').write_text('# Canonical drift 2026-10-29\n\n'+json.dumps(obj,ensure_ascii=False,indent=2,default=str)+'\n')
 print(json.dumps({'mismatch_cells':len(rows),'log_rows':len(runrows),'log_scope_matches':len(touched)},ensure_ascii=False))
if __name__=='__main__':main()
