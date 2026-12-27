import pytest
from scripts.review.apply_capex_fnguide_basis_20261031 import plan
def test_id_missing_held():
 c,h=plan([{'field':'capex','group_key':'g'}]); assert not c and h[0][1]=='ID_MISSING'
def test_unsupported_field_held():
 c,h=plan([{'id':1,'field':'revenue','group_key':'g'}]); assert not c and h[0][1]=='FIELD_UNSUPPORTED'
def test_valid_capex_dryrun():
 c,h=plan([{'id':1,'field':'capex_q','group_key':'g'}]); assert len(c)==1 and not h

def test_q4_sanity_rule_is_documented():
    source=open('scripts/review/apply_capex_fnguide_basis_20261031.py').read()
    assert "Q4_SANITY" in source and "Q3_SOURCE_MIXED" in source
