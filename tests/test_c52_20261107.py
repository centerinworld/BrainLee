import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ART=ROOT/'research_outputs/sessionC_cf39_official_v2_20261107.json'

def test_key_db_assert_and_partition():
    x=json.loads(ART.read_text())
    assert x['official_key_sha256'].startswith('a37141092bacaf90')
    assert x['key_db_asserted']==39
    assert x['counts']=={'over_tolerance':11,'within_tolerance':28}

def test_quarter_column_mapping_and_candidate_hash():
    x=json.loads(ART.read_text())
    assert all((r['db_column']==r['field'] if r['quarter']==0 else r['db_column']==r['field']+'_q') for r in x['rows'])
    assert len(x['candidates'])==11
    assert x['apply_cell_fixes_dry_run']['returncode']==1
    assert 'not_whitelisted' in x['apply_cell_fixes_dry_run']['stderr']

def test_no_database_write():
    assert json.loads(ART.read_text())['read_only'] is True
    assert json.loads(ART.read_text())['db_writes']==0
