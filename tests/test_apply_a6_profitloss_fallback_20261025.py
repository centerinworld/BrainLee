import pytest
from scripts.review.apply_a6_profitloss_fallback_20261025 import APPROVED, approval_ok, require_canonical, validate_value_state


def test_296640_excluded():
    assert ("296640", 2022) not in APPROVED
    assert len(APPROVED) == 11


def test_approval_ref_required():
    assert not approval_ok(None)
    assert not approval_ok("placeholder")
    assert approval_ok("user_approved_20261025_a6_rounding_batch11")


def test_drift_and_idempotence_states_are_distinct():
    old, new = APPROVED[("257720", 2022)]
    assert old != new
    assert new not in (old, None)
    assert 999.0 not in (old, new)


def test_drift_is_rejected_and_already_applied_is_zero_change():
    old, new = APPROVED[("257720", 2022)]
    with pytest.raises(RuntimeError):
        validate_value_state(999.0, old, new)
    assert validate_value_state(new, old, new) is True


def test_missing_canonical_is_fail_closed():
    with pytest.raises(RuntimeError, match="CANONICAL_MISSING"):
        require_canonical(None)
    assert require_canonical((123, 1.0))[0] == 123
