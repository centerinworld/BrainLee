from scripts.review.build_field_verification_20261003 import UNVERIFIABLE_DDL, validate_unverifiable_evidence
from routes.cell_status import LABELS
def evidence(): return {'raw_paths':['a','b'],'rcept_nos':['1','2'],'period_values':{'q1':1},'inconsistency_type':'누계 감소','correction_filing_check':{'result_count':0},'db_value':1,'fnguide_value':2}
def test_contract_and_missing_evidence():
    assert validate_unverifiable_evidence('UNVERIFIABLE_SOURCE_INCONSISTENT', evidence())
    bad=evidence(); bad.pop('period_values')
    assert not validate_unverifiable_evidence('UNVERIFIABLE_SOURCE_INCONSISTENT', bad)
    assert 'UNVERIFIABLE_SOURCE_INCONSISTENT' in UNVERIFIABLE_DDL
def test_label(): assert LABELS['UNVERIFIABLE_SOURCE_INCONSISTENT']=='원문 자체 불일치(정정공시 없음)'
