import importlib.util
import pytest
pytest.importorskip("scripts.ops.bt_hypothesis_identity", reason="missing tracked scripts.ops.bt_hypothesis_identity module")
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "selected_replays", ROOT / "scripts/ops/run_selected_strategy_replays.py"
)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_new_rebase_run_set_config_activates_pit_without_changing_legacy_params():
    config = {
        "run_set_id": "rs_20261115_rebase_pilot",
        "defaults": {"pit_financials": True},
    }
    script = MOD._build_call_script("run_backtest_minervini_trend_template", {}, "rp1", config)
    assert "pit_financials=True" in script
    legacy = MOD._build_call_script("run_backtest_minervini_trend_template", {}, "rp2")
    assert "pit_financials" not in legacy


def test_run_set_config_declares_exact_member_scope():
    config = {
        "run_set_id": "rs_20261115_rebase_pilot",
        "defaults": {"pit_financials": True},
        "members": [{"strategy": "minervini", "period_label": "24.6~25.5",
                     "start_date": "2024-06-01", "end_date": "2025-05-31"}],
    }
    assert MOD._config_scope(config) == {
        ("minervini", "24.6~25.5", "2024-06-01", "2025-05-31")
    }


def test_pit_run_set_uses_current_patched_source_and_persists_member_identity():
    config = {
        "run_set_id": "rs_20261115_rebase_pilot",
        "source_commit": "HEAD",
        "source_files": ["pit_reader.py"],
        "defaults": {"pit_financials": True},
        "members": [{"strategy": "minervini", "period_label": "24.6~25.5",
                     "start_date": "2024-06-01", "end_date": "2025-05-31"}],
    }
    assert MOD._target_commit(config) == "HEAD"
    script = MOD._build_call_script("run_backtest_minervini_trend_template", {}, "rp1", config)
    assert "run_set_id='rs_20261115_rebase_pilot'" in script
    assert "run_set_member=" in script
    assert "d08d692" not in script
    assert "period_label" in script


def test_pit_config_requires_declared_source_files_and_exact_scope():
    config = {
        "run_set_id": "rs_20261115_rebase_pilot",
        "source_commit": "HEAD",
        "defaults": {"pit_financials": True},
        "members": [{"strategy": "minervini", "period_label": "24.6~25.5",
                     "start_date": "2024-06-01", "end_date": "2025-05-31"}],
        "source_files": ["pit_reader.py"],
    }
    MOD._validate_run_set_config(config, config["members"])
    config["members"].append(dict(config["members"][0]))
    try:
        MOD._validate_run_set_config(config, config["members"][:1])
    except SystemExit as exc:
        assert "duplicate" in str(exc)
    else:
        raise AssertionError("duplicate PIT members must be rejected")


def test_legacy_replay_keeps_historical_target_commit():
    assert MOD._target_commit(None) == MOD.TARGET_COMMIT
