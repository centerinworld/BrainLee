from scripts.review.apply_master_status_20261027 import master_state_changed


def test_halted_to_tradable_transition_is_a_change():
    assert master_state_changed(1, 0) is True
    assert master_state_changed(0, 1) is True


def test_unchanged_status_does_not_create_a_change_or_log_candidate():
    assert master_state_changed(1, 1) is False
    assert master_state_changed(0, 0) is False
