import json
import sqlite3
import sys
from pathlib import Path

import pytest

import btfix_p1_8 as p18


def test_dirty_worktree_is_hashed_and_requires_explicit_flag(monkeypatch, tmp_path):
    monkeypatch.setattr(p18, "_git", lambda *args, root: "HEAD" if args[0] == "rev-parse" else " M file.py\0")
    (tmp_path / "file.py").write_text("changed")
    state = p18.git_state(tmp_path)
    assert state["dirty"] is True and state["dirty_tree_sha256"]
    with pytest.raises(RuntimeError, match="dirty worktree"):
        p18.enforce_engine_boundary(root=tmp_path, run_set_id="rs_20261115_rebase_x", file_sink=str(tmp_path / "sink"))
    assert p18.enforce_engine_boundary(root=tmp_path, run_set_id="rs_20261115_rebase_x", file_sink=str(tmp_path / "sink"), allow_dirty=True)


def test_legacy_run_sets_do_not_opt_into_boundary(tmp_path):
    assert p18.enforce_engine_boundary(root=tmp_path, run_set_id="legacy", file_sink=None) is None


def test_manifest_records_code_config_rules_snapshot_seed_and_runtime(tmp_path, monkeypatch):
    config = tmp_path / "config.json"; config.write_text('{"run_set_id":"rs_20261115_rebase_x"}')
    rule = tmp_path / "rule.json"; rule.write_text('{"rule":1}')
    monkeypatch.setattr(p18, "_git", lambda *args, root: "HEAD" if args[0] == "rev-parse" else "")
    manifest = p18.build_run_manifest(
        root=tmp_path, run_id="r1", strategy="minervini",
        params={"run_set_id":"rs_20261115_rebase_x", "random_seed": 7},
        source_snapshot={"fingerprint":"snap-1"}, data_revision_extras={"rows": 3},
        config_path=str(config), rule_files=[str(rule)],
    )
    assert manifest["code"]["commit"] == "HEAD"
    assert manifest["config"]["sha256"] == p18.sha256_file(config)
    assert manifest["rule_files"][str(rule)] == p18.sha256_file(rule)
    assert manifest["db_snapshot"]["snapshot_id"] == "snap-1"
    assert manifest["seeds"] == {"random_seed": 7}
    assert "python" in manifest["runtime"] and "packages" in manifest["runtime"]


def test_manifest_fails_closed_for_missing_config_or_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(p18, "_git", lambda *args, root: "HEAD" if args[0] == "rev-parse" else "")
    with pytest.raises(RuntimeError, match="config is missing"):
        p18.build_run_manifest(
            root=tmp_path, run_id="r1", strategy="minervini",
            params={"run_set_id": "rs_20261115_rebase_x"},
            source_snapshot={}, data_revision_extras={},
            config_path=str(tmp_path / "missing.json"), rule_files=[],
        )
    config = tmp_path / "config.json"; config.write_text("{}")
    with pytest.raises(RuntimeError, match="declared input is missing"):
        p18.build_run_manifest(
            root=tmp_path, run_id="r1", strategy="minervini",
            params={"run_set_id": "rs_20261115_rebase_x"},
            source_snapshot={}, data_revision_extras={},
            config_path=str(config), rule_files=["missing.rule"],
        )


def test_replay_launcher_is_outside_worktree(tmp_path, monkeypatch):
    from scripts.ops.run_selected_strategy_replays import _run_replay_in_worktree

    temp_root = tmp_path / "tmp"
    temp_root.mkdir()
    monkeypatch.setenv("TMPDIR", str(temp_root))
    ok, output = _run_replay_in_worktree(tmp_path, "print('ok')", sys.executable)
    assert ok and "ok" in output
    assert list(tmp_path.iterdir()) == [temp_root]


def test_pit_snapshot_hash_changes_when_value_changes():
    import backtest_common

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE financial_facts_pit (stock_code TEXT, value REAL)")
    conn.executemany("INSERT INTO financial_facts_pit VALUES (?, ?)", [("000001", 1), ("000002", 2)])
    first = backtest_common._data_revision_extras(conn)["financial_facts_pit"]
    conn.execute("UPDATE financial_facts_pit SET value=3 WHERE stock_code='000002'")
    second = backtest_common._data_revision_extras(conn)["financial_facts_pit"]
    assert first[0] == second[0] == 2
    assert first[1] != second[1]


def test_legacy_summary_is_parsed_by_names_not_positions():
    result = p18.capture_result_payload({"result": {
        "total_return_pct": "V-SECTOR 2022-11~2023-10 | 매수31건 | 자본수익35.9% | 승률39%",
        "total_trades": 35.95, "win_rate": 38.7, "max_drawdown_pct": 31,
    }})
    assert result["metrics"] == {"total_return_pct": 35.9, "max_drawdown_pct": None, "total_trades": 31, "win_rate": 39.0}
    assert "max_drawdown_pct_invalid_or_shifted" in result["schema_errors"]


def test_valid_metrics_and_equity_are_preserved():
    result = p18.capture_result_payload({"result": {
        "total_return_pct": 12.3, "max_drawdown_pct": -4.5, "total_trades": 8, "win_rate": 50,
        "trades": [{"code":"005930"}], "equity_curve": [{"date":"2020-01-01","equity":100}]
    }})
    assert result["status"] == "complete"
    assert result["metrics"]["max_drawdown_pct"] == -4.5
    assert result["trades"] == [{"code":"005930"}]
    assert result["equity_curve"] == [{"date":"2020-01-01","equity":100}]


def test_positive_mdd_and_non_integer_trades_are_rejected_not_shifted():
    result = p18.capture_result_payload({"result": {
        "total_return_pct": 34.14, "max_drawdown_pct": 101, "total_trades": 18.27, "win_rate": 0,
    }})
    assert result["metrics"]["max_drawdown_pct"] is None
    assert result["metrics"]["total_trades"] is None


def test_canonical_sink_capture_preserves_named_metrics(tmp_path):
    from scripts.ops.run_selected_strategy_replays import _capture_canonical_sink_result

    run_id = "rp_st05"
    (tmp_path / f"result_{run_id}.json").write_text(json.dumps({"result": {
        "total_return_pct": 12.5,
        "max_drawdown_pct": -7.25,
        "total_trades": 11,
        "win_rate": 54.5,
        "trades": [{"code": "005930"}],
        "equity_curve": [{"date": "2024-06-03", "equity": 100}],
    }}))

    captured = _capture_canonical_sink_result(tmp_path, run_id)

    assert captured["status"] == "complete"
    assert captured["metrics"] == {
        "total_return_pct": 12.5,
        "max_drawdown_pct": -7.25,
        "total_trades": 11,
        "win_rate": 54.5,
    }
    assert json.loads((tmp_path / f"result_canonical_{run_id}.json").read_text()) == captured
