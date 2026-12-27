from scripts.review.apply_cell_fixes import TABLES
from scripts.review.register_unverifiable_20261107 import _reason_constraint_sql
from scripts.review.build_field_verification_20261003 import UNVERIFIABLE_REASON_CODES

def test_financial_da_amortization_whitelist():
    assert 'depreciation_amortization' in TABLES['financial_data']

def test_constraint_is_derived_from_single_reason_set():
    for code in UNVERIFIABLE_REASON_CODES:
        assert code in _reason_constraint_sql()
