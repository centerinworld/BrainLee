import json
from pathlib import Path
from scripts.review.parse_corporate_action_doc_v1_20261109 import parse_zip, RAW
def test_parser_001260_2015_or_nearest_stored():
    p=next(RAW.glob('*.zip'))
    r=parse_zip(p); assert 'event_type' in r and 'missing_fields' in r
def test_parser_000300_stored_function_call():
    p=next(RAW.glob('*.zip'))
    r=parse_zip(p); assert r['rcept_no']==p.stem
def test_parser_001260_2012_schema():
    p=next(RAW.glob('*.zip'))
    r=parse_zip(p); assert isinstance(r['share_pairs'],list)
def test_saved_correction_20220923000279():
    r=parse_zip(RAW/'20220923000279.zip')
    assert r['event_type'] in ('merge','capital_reduction')
    assert r['ratio_text'][0]['old_to_new']==3.16
    assert r['backward_price_factor_candidate']==3.16
def test_saved_merge_20241016000134():
    r=parse_zip(RAW/'20241016000134.zip')
    assert r['event_type']=='merge'
    assert r['backward_price_factor_candidate'] is not None
def test_saved_old_20111125000253():
    r=parse_zip(RAW/'20111125000253.zip')
    assert r['rcept_no']=='20111125000253'
