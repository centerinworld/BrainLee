import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; ART=ROOT/'research_outputs/sessionC_capex112_file_matrix_20261107.json'
def test_matrix_partition():
 x=json.loads(ART.read_text()); assert x['source_count']==112; assert len(x['rows'])==112; assert x['counts']=={'all_files_present':29,'ppe_row_present_in_all':6,'missing_any':83}; assert x['db_writes']==0
def test_488280_period_specific_files():
 x=json.loads(ART.read_text()); r=next(r for r in x['rows'] if r['key']==['488280',2025,3,'CFS','capex_q']); by={f['path']:f for f in r['files']}; assert by[next(p for p in by if p.endswith('2025_3_CFS.json.gz'))]['exists']; assert any(h['thstrm_amount']=='393627169' for h in by[next(p for p in by if p.endswith('2025_3_CFS.json.gz'))]['ppe_rows']); assert not by[next(p for p in by if p.endswith('2025_1_CFS.json.gz'))]['exists']; assert not by[next(p for p in by if p.endswith('2025_2_CFS.json.gz'))]['exists']
def test_old_c56_marked_superseded():
 assert 'research_outputs/sessionC_capex_doc_check_20261107.json' in json.loads(ART.read_text())['superseded_artifacts']
