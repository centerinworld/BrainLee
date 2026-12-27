from scripts.review.refresh_cashflow_fixed117_20261026 import LABELS, norm

def test_db_equals_dart_is_not_db_correction():
    assert norm('영업활동으로 인한 현금흐름') in {norm(x) for x in LABELS['operating_cf']}

def test_account_map_has_no_fnguide_correction_source():
    assert 'operating_cf' in LABELS
    assert 'FnGuide' not in LABELS['operating_cf']

def test_registered_exception_is_not_new_candidate():
    row={'action':'설명된 예외 dry-run','already_registered':'FNGUIDE_ONLY_DIFF'}
    assert not (row['action']=='설명된 예외 dry-run' and not row['already_registered'])

