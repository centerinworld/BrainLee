from pathlib import Path

def test_rehearsal_script_is_read_only():
    s=(Path(__file__).parents[1]/'scripts/review/rehearse_q3_pipeline_20261031.py').read_text()
    assert 'connect_primary_db(readonly=True)' in s
    assert 'api_calls' in s and 'db_writes' in s
