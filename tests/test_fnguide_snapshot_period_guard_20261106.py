from scripts.review.build_field_verification_20261003 import snapshot_conflicts_with_raw


def test_snapshot_period_guard_rejects_shifted_value():
    assert snapshot_conflicts_with_raw(6_875_000_000, 10_020_000_000)


def test_snapshot_period_guard_accepts_same_period_with_tolerance():
    assert not snapshot_conflicts_with_raw(10_020_000_000, 10_020_100_000)


def test_snapshot_period_guard_does_not_invent_conflict_for_missing_evidence():
    assert not snapshot_conflicts_with_raw(None, 10_020_000_000)
    assert not snapshot_conflicts_with_raw(10_020_000_000, None)
