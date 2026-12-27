import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; ART=ROOT/'research_outputs/sessionC_capex_doc_check_20261107.json'
def test_partition_and_document_counts():
 x=json.loads(ART.read_text()); assert x['read_only'] and x['db_writes']==0; assert x['baseline_intersection_count']==112; assert x['document_present_count']==66; assert x['document_missing_count']==46; assert x['asserts']['partition']
def test_two_document_parses_have_raw_lines_and_units_field():
 x=json.loads(ART.read_text()); docs=[r for r in x['results'] if r['documents']][:2]; assert len(docs)==2; assert all('document_paths' in r and r['documents'][0]['status']=='parsed' for r in docs); assert all('matches' in r['documents'][0] and 'units' in r['documents'][0] for r in docs)
def test_no_amount_conversion():
 assert json.loads(ART.read_text())['no_amount_conversion'] is True
