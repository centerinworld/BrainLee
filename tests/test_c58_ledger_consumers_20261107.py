import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; ART=ROOT/'research_outputs/sessionC_ledger_dup_consumers_20261107.json'
def test_three_sample_keys_are_fixed():
 x=json.loads(ART.read_text()); assert len(x['sample_results'])==3
 assert x['sample_results'][0]['kpi_setdefault_id']==119223
 assert x['sample_results'][1]['q4_writer_first_id']==748049
 assert x['sample_results'][2]['kpi_setdefault_id']==642395
def test_selection_conflict_is_recorded():
 x=json.loads(ART.read_text()); assert x['sample_results'][0]['stock_bundle_distinct_on_id']==40568; assert x['sample_results'][0]['kpi_setdefault_id']!=x['sample_results'][0]['stock_bundle_distinct_on_id']
def test_read_only():
 x=json.loads(ART.read_text()); assert x['read_only'] and x['db_writes']==0; assert len(x['consumer_inventory'])==8
