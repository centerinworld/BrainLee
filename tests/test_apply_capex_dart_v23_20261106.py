import pytest
from scripts.review.apply_capex_dart_v23_20261106 import verify_before, verify_rowcount, run, APPROVAL

def test_normal_apply_guards():
    verify_before(10,10); verify_before(None,None); verify_rowcount(32,32,"rows")
def test_before_drift_raises():
    with pytest.raises(AssertionError, match="DRIFT"): verify_before(11,10)
def test_lock_failure_is_not_swallowed(monkeypatch):
    import scripts.review.apply_capex_dart_v23_20261106 as m
    monkeypatch.setattr(m, 'acquire_global_write_lock', lambda c: (_ for _ in ()).throw(RuntimeError('lock busy')))
    with pytest.raises(RuntimeError, match='lock busy'): run(False, None, connection=object())
def test_rowcount_mismatch_raises():
    with pytest.raises(AssertionError, match="rows:31!=32"): verify_rowcount(31,32,"rows")
