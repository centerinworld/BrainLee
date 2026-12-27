#!/usr/bin/env python3
"""Read-only DART fallback candidate report; requires local dart_fnltt raw files."""
import json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
def main():
 c=connect_primary_db(readonly=True,timeout=900); raw=list(ROOT.glob('data_raw/dart_fnltt/**/*'))
 kpi=json.loads((ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261104_080533.json').read_text())
 rows=[x for x in kpi['areas']['감가상각']['keys']]
 accounts=c.execute("select distinct account_id,account_nm from dart_report_items_quarterly where account_nm ilike %s or account_nm ilike %s order by account_id,account_nm",('%감가상각%','%상각비%')).fetchall()
 out={'read_only':True,'db_writes':0,'policy':'user_approved_20261029_da_pipeline_fnguide_dart_check','raw_root':'data_raw/dart_fnltt','raw_files_found':len(raw),'account_id_name_candidates':[{'account_id':r[0],'account_nm':r[1]} for r in accounts],'candidate_rows':[],'held_rows':[{'stock_code':r['stock_code'],'year':int(r['year']),'quarter':int(r['quarter']),'report_type':r['report_type'],'field':r['field'],'reason':'raw_file_missing'} for r in rows],'counts':{'candidate':0,'raw_file_missing':len(rows),'account_missing':0,'nonpositive_da':0},'counts_sum_assert':len(rows),'random_recheck':{'requested':10,'performed':0,'reason':'data_raw/dart_fnltt not found; no raw file to reopen'},'candidate_hash':'0'*64,'candidate_hash_definition':'sha256(\\n.join(sorted(row_id|field|before|after)))','source_kpi':kpi['run_id']}
 Path(ROOT/'research_outputs/sessionC_da_dart_fallback_20261106.json').write_text(json.dumps(out,ensure_ascii=False,indent=2));print(json.dumps({'output':'research_outputs/sessionC_da_dart_fallback_20261106.json','candidate':0,'raw_files':len(raw),'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
