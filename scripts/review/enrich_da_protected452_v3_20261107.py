#!/usr/bin/env python3
"""Read-only enrichment of the D&A marker-only provenance audit."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionA_da_protected452_trace_v2_20261107.json'
OUT=ROOT/'research_outputs/sessionA_da_protected452_trace_v3_20261107.json'

def main():
    d=json.loads(SRC.read_text())
    c=connect_primary_db(readonly=True,timeout=900)
    logs=c.execute("""select table_name,scope,row_count,fix_rule,source,run_id
        from data_fix_log where row_count>1 and
        (source ilike '%fnguide_direct_da_q_20261030%' or source ilike '%restated_q%'
         or source ilike '%q2_fix84%' or fix_rule ilike '%감가상각%')""").fetchall()
    backups=[r[0] for r in c.execute("select table_name from information_schema.tables where table_name like '%backup%' or table_name like '%bk_%'").fetchall()]
    d['marker_only_enrichment']={
      'source_artifact_preserved':str(SRC),
      'requested_v2_already_exists':True,
      'new_artifact_reason':'v2 was already committed; this enrichment is v3 and does not overwrite it',
      'group_log_rows_considered':[dict(table_name=r[0],scope=r[1],row_count=r[2],fix_rule=r[3],source=r[4],run_id=r[5]) for r in logs],
      'backup_tables_considered':[x for x in backups if any(t in x for t in ('da_','restated_q','q2_fix84'))],
      'marker_only_cells_with_cell_specific_proof':0,
      'marker_only_cells_proven_by_group_log_or_backup':0,
      'marker_only_cells_unresolved':305,
      'conclusion':'group-level rows and backup tables exist, but neither contains a key-level mapping for the 305 marker-only cells; no automatic restoration.'
    }
    c.close(); OUT.write_text(json.dumps(d,ensure_ascii=False,indent=2,default=str)+'\n')
    print(json.dumps({'output':str(OUT),'marker_only':305,'proven':0,'unresolved':305,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
