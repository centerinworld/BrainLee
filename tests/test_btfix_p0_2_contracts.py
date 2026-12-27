import importlib.util
import json
from pathlib import Path

import pytest
pytest.importorskip("scripts.ops.bt_hypothesis_identity", reason="missing tracked scripts.ops.bt_hypothesis_identity module")

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "selected_replays_p0_2", ROOT / "scripts/ops/run_selected_strategy_replays.py"
)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

from btfix_p0_2 import (
    approximate_quality,
    enforce,
    pit_universe_eligible,
    pit_universe_sql,
    filter_price_rows_pit,
    report_from_entries,
)


def test_only_new_rebase_run_sets_force_p0_2_flags():
    assert enforce("rs_20261115_rebase_pilot", None, True, True) == (True, True, True)
    assert enforce("legacy", None, False, False) == (False, False, False)


def test_partial_rebase_opt_in_fails_closed():
    with pytest.raises(ValueError, match="P0-2"):
        enforce("rs_20261115_rebase_pilot", True, True, False)


def test_legacy_cannot_opt_into_adjusted_or_pit_universe():
    with pytest.raises(ValueError, match="run_set_id"):
        enforce("legacy", True, True, False)
    with pytest.raises(ValueError, match="run_set_id"):
        enforce("legacy", False, True, True)
    with pytest.raises(ValueError, match="run_set_id"):
        enforce("legacy", False, True, False, pit_financials=True)


def test_sinked_pre_engine_router_connection_is_read_only(monkeypatch, tmp_path):
    import backtest_common as common
    import backtest_strategies.minervini_trend_template as minervini

    calls = []

    class ReadOnlyConnection:
        def close(self):
            pass

    def guarded_connect(*, readonly=False, **kwargs):
        calls.append(bool(readonly))
        if not readonly:
            raise AssertionError("pre-engine sink loader opened a writable DB connection")
        return ReadOnlyConnection()

    monkeypatch.setenv("BT_FILE_SINK_DIR", str(tmp_path / "sink"))
    monkeypatch.setattr(common, "connect_primary_db", guarded_connect)
    conn = minervini.sqlite3.connect(common.DB_PATH, timeout=60)
    conn.close()
    assert calls == [True]


def test_file_sink_replay_has_no_writable_db_path(monkeypatch, tmp_path):
    import backtest_common as common
    import run_registry

    class GuardConnection:
        def execute(self, sql, params=()):
            text = str(sql).strip().upper()
            assert not any(text.startswith(word) for word in
                           ("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"))
            class Result:
                def fetchone(self):
                    return None
                def fetchall(self):
                    return []
            return Result()
        def close(self):
            pass

    calls = []
    def guarded_connect(*, readonly=False, **kwargs):
        calls.append(bool(readonly))
        if not readonly:
            raise AssertionError("file-sink replay opened a writable DB connection")
        return GuardConnection()

    sink = tmp_path / "sink"
    sink.mkdir()
    (sink / "run_spec_r1.json").write_text(json.dumps({"run_hash": "hash-r1"}))
    monkeypatch.setenv("BT_FILE_SINK_DIR", str(sink))
    monkeypatch.setattr(common, "connect_primary_db", guarded_connect)
    monkeypatch.setattr(run_registry, "connect_primary_db", guarded_connect)

    common.init_backtest_db()
    common.record_requested_end("r1", "2025-05-31", "2025-05-30")
    common._save_result("r1", {"_equity_full": [], "total_return_pct": 0})
    run_registry.register_artifact("hash-r1", "result", True, {"ok": True})
    common._register_execution_artifacts("r1", 100, 100)

    assert calls and all(calls), "all sink DB connections must be read-only"
    assert (sink / "result_r1.json").exists()
    assert (sink / "artifact_hash-r1_result.json").exists()


def test_legacy_call_script_has_no_new_price_universe_flags():
    script = MOD._build_call_script("run_backtest_minervini_trend_template", {}, "legacy1")
    assert "adjusted_prices" not in script
    assert "pit_universe" not in script
    legacy_config = {"run_set_id": "legacy_run", "defaults": {
        "adjusted_prices": True, "asof_mktcap": True, "pit_universe": True,
    }}
    legacy_script = MOD._build_call_script(
        "run_backtest_minervini_trend_template", {}, "legacy2", legacy_config
    )
    assert "adjusted_prices" not in legacy_script
    assert "pit_universe" not in legacy_script


def test_rebase_config_forwards_all_three_flags():
    config = {
        "run_set_id": "rs_20261115_rebase_pilot",
        "defaults": {"pit_financials": True, "adjusted_prices": True,
                     "asof_mktcap": True, "pit_universe": True},
    }
    script = MOD._build_call_script("run_backtest_minervini_trend_template", {}, "r1", config)
    assert "adjusted_prices=True" in script
    assert "asof_mktcap=True" in script
    assert "pit_universe=True" in script


def test_legacy_pit_financials_flag_is_rejected_at_engine_boundary():
    import btfix_p0_2

    with pytest.raises(ValueError, match="run_set_id"):
        btfix_p0_2.enforce("legacy", None, True, False, pit_financials=True)


def test_universe_sql_is_date_effective_and_quarantines_approximate_cohorts():
    sql = pit_universe_sql().lower()
    assert "effective_from" in sql and "effective_to" in sql
    assert "not like '%approx%'" in sql
    assert "not like '%current%'" in sql
    assert "not like '%ineligible%'" in sql
    assert "is_tradable=1" in sql


def test_quality_classifier_blocks_current_and_approximate_rows_only():
    assert approximate_quality("observed") is False
    assert approximate_quality("official_krx_daily") is False
    assert approximate_quality("observed_price_interval_approx") is True
    assert approximate_quality("current_fallback_approx") is True
    assert approximate_quality("pre_official_equity_reference_ineligible") is True


def test_pit_universe_rechecks_each_signal_date_and_normalizes_compact_dates():
    intervals = [
        ("20240102", "2024-06-10", 1, 0, "KOSDAQ", "주권", "official_krx_daily"),
    ]
    assert pit_universe_eligible(intervals, "2024-01-02") is True
    assert pit_universe_eligible(intervals, "2024-06-09") is True
    assert pit_universe_eligible(intervals, "2024-06-10") is False  # end is exclusive
    assert pit_universe_eligible(intervals, "2023-12-29") is False


def test_pit_universe_fails_closed_for_quarantined_or_missing_intervals():
    quarantined = [("2024-01-01", None, 1, 0, "KOSPI", "주권", "pre_official_ineligible")]
    assert pit_universe_eligible(quarantined, "2024-02-01") is False
    assert pit_universe_eligible((), "2024-02-01") is False


def test_pit_loader_removes_prelisting_rows_before_indicator_warmup():
    rows = [
        ("2023-12-29", 90),
        ("2024-01-02", 100),
        ("2024-01-03", 101),
        ("2024-06-10", 102),
    ]
    intervals = [("2024-01-02", "2024-06-10", 1, 0, "KOSDAQ", "주권", "official")]
    assert filter_price_rows_pit(rows, intervals) == rows[1:3]


def test_factor_coverage_reports_missing_factors_without_guessing():
    result = report_from_entries({
        "A": {"adj_factor": [1.0, 0.5], "breaks": []},
        "B": {"adj_factor": [1.0, 1.0], "breaks": ["2024-01-03"]},
    })
    assert result == {
        "stocks": 2,
        "stocks_adjusted": 1,
        "stocks_with_unresolved_breaks": 1,
        "stocks_without_confirmed_factor": 1,
    }
