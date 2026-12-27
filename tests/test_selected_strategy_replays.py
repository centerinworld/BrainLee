from pathlib import Path
import pytest
pytest.importorskip("scripts.ops.bt_hypothesis_identity", reason="missing tracked scripts.ops.bt_hypothesis_identity module")

from scripts.ops.run_selected_strategy_replays import (
    _build_call_script,
    _replay_run_id,
    _snapshot_drift,
)


def test_generated_replay_call_uses_python_boolean_literals():
    script = _build_call_script(
        "run_backtest_composite",
        {"start": "2020-01-01", "end": "2020-12-31", "use_event_bonus": True},
        "rp_test",
    )
    assert "use_event_bonus=True" in script
    assert "use_event_bonus=true" not in script


def test_composite_replay_preserves_max_positions_parameter_name():
    script = _build_call_script(
        "run_backtest_composite",
        {"start": "2020-01-01", "end": "2020-12-31", "max_positions": 10},
        "rp_test",
    )
    assert "max_positions=10" in script
    assert "max_pos=10" not in script


def test_replay_preserves_selection_and_price_basis_parameters():
    script = _build_call_script(
        "run_backtest_v12",
        {"start": "2020-01-01", "end": "2020-12-31",
         "adjusted_prices": True, "selection_order": "code"},
        "rp_test",
    )
    assert "adjusted_prices=True" in script
    assert "selection_order='code'" in script


def test_minervini_replay_does_not_pass_generic_market_filter():
    script = _build_call_script(
        "run_backtest_minervini_trend_template",
        {"start": "2024-06-01", "end": "2025-05-31", "use_market_filter": True},
        "rp_minervini",
    )
    assert "use_market_filter" not in script


def test_minervini_replay_drops_other_generic_engine_parameters():
    script = _build_call_script(
        "run_backtest_minervini_trend_template",
        {"start": "2024-06-01", "end": "2025-05-31", "fast_crash_gate": True,
         "max_new_per_month": 10, "chart_confluence": True},
        "rp_minervini",
    )
    assert "fast_crash_gate" not in script
    assert "max_new_per_month" not in script
    assert "chart_confluence=True" in script


def test_manifest_replay_can_use_dirty_worktree_opt_in():
    # A manifest already proves its BT-FIX run-set id; the flag must remain
    # available when its config is loaded from the manifest path.
    source = Path("scripts/ops/run_selected_strategy_replays.py").read_text()
    assert "elif args.allow_dirty_worktree and not manifest_payload:" in source


def test_source_snapshot_drift_blocks_exact_replay():
    original = {"_source_snapshot": {
        "fingerprint_version": "v2",
        "fingerprint": "old",
        "revision_fingerprint": "old-rev",
        "period": ["2020-03-01", "2021-11-30"],
    }}
    current = {
        "fingerprint_version": "v2",
        "fingerprint": "new",
        "revision_fingerprint": "new-rev",
        "period": ["2020-03-01", "2021-11-30"],
    }
    drift = _snapshot_drift(original, current)
    assert set(drift) == {"fingerprint", "revision_fingerprint"}


def test_identical_source_snapshot_has_no_drift():
    snapshot = {
        "fingerprint_version": "v2",
        "fingerprint": "same",
        "revision_fingerprint": "same-rev",
        "period": ["2020-03-01", "2021-11-30"],
    }
    assert _snapshot_drift({"_source_snapshot": snapshot}, snapshot) == {}


def test_pit_content_drift_blocks_exact_replay():
    source = {
        "fingerprint_version": "v2",
        "fingerprint": "same",
        "revision_fingerprint": "same-rev",
        "period": ["2024-06-01", "2025-05-31"],
    }
    params = {
        "_source_snapshot": source,
        "_data_revision_extras": {
            "financial_facts_pit": [877443, "old-content"],
        },
    }
    current = {**source, "_data_revision_extras": {
        "financial_facts_pit": [877443, "new-content"],
    }}
    drift = _snapshot_drift(params, current)
    assert "data_revision_extras.financial_facts_pit" in drift


def test_replay_run_id_is_stable():
    assert _replay_run_id("64adca5b") == "rp_64adca5b"
    assert _replay_run_id("64adca5b") == _replay_run_id("64adca5b")
