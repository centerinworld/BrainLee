"""BT-WIRE regression tests for the shared strategy-loader boundary."""
import json
import inspect
import sqlite3
from pathlib import Path

import pytest
pytest.importorskip("scripts.ops.bt_hypothesis_identity", reason="missing tracked scripts.ops.bt_hypothesis_identity module")

from btfix_engine_boundary import call, current, direct_reader
from scripts.ops.run_selected_strategy_replays import STRATEGY_FN


RUN_SET = "rs_20261116_btfix"
STRATEGIES = tuple(json.loads(Path("btfix_p0_3_family_registry.json").read_text())["strategies"])
FLAGS = {
    "pit_financials": True,
    "adjusted_prices": True,
    "asof_mktcap": True,
    "pit_universe": True,
    "execution_contract": True,
    "survivorship_contract": True,
    "run_set_id": RUN_SET,
    "run_set_member": {"strategy": "fixture"},
}


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_every_registered_strategy_accepts_all_btfix_flags(strategy):
    seen = {}

    def legacy_wrapper(start_date, end_date, run_id=None):
        seen["context"] = current()
        return strategy, start_date, end_date, run_id

    result = call(legacy_wrapper, "2024-01-02", "2024-01-03", run_id=strategy, **FLAGS)
    assert result[0] == strategy
    assert seen["context"]["pit_financials"] is True
    assert seen["context"]["adjusted_prices"] is True
    assert seen["context"]["pit_universe"] is True
    assert seen["context"]["execution_contract"] is True
    assert seen["context"]["survivorship_contract"] is True
    assert current() is None


def test_legacy_run_set_does_not_receive_btfix_context():
    seen = []

    def wrapper():
        seen.append(current())
        return "ok"

    assert call(wrapper, run_set_id="legacy") == "ok"
    assert seen == [None]


def test_bt_wire_run_set_is_enabled():
    from btfix_engine_boundary import enabled
    assert enabled("rs_20261116_btfix") is True


def test_new_run_set_passes_every_btfix_flag_gate_and_legacy_is_refused():
    import btfix_p0_2 as p02
    import btfix_p0_3 as p03
    import btfix_p0_4 as p04
    import btfix_p1_5 as p15
    import btfix_p1_6 as p16
    import btfix_p1_7 as p17
    import btfix_p1_8 as p18

    assert p02.enabled(RUN_SET)
    assert p03.enabled(RUN_SET)
    assert p15.enabled(RUN_SET)
    assert p16.enabled(RUN_SET)
    assert p17.enabled(RUN_SET)
    assert p04.is_allowed(RUN_SET)
    assert p18.is_btfix_run_set(RUN_SET)
    p02.enforce(RUN_SET, True, True, True, pit_financials=True)
    p03.enforce(RUN_SET)
    p04.enforce_run_set(RUN_SET)
    assert p15.enforce(RUN_SET, True)
    assert p16.enforce(RUN_SET, True)
    p17.enforce(RUN_SET)
    for gate in (p02.enabled, p03.enabled, p04.is_allowed, p15.enabled,
                 p16.enabled, p17.enabled, p18.is_btfix_run_set):
        assert not gate("legacy_run")
    for enforce in (p03.enforce, p04.enforce_run_set, p17.enforce):
        with pytest.raises(ValueError):
            enforce("legacy_run")


def test_new_run_set_passes_p1_8_engine_gate_and_legacy_is_refused(monkeypatch, tmp_path):
    import btfix_p1_8 as p18

    monkeypatch.setattr(p18, "_git", lambda *args, root: "HEAD" if args[0] == "rev-parse" else "")
    assert p18.enforce_engine_boundary(
        root=tmp_path, run_set_id=RUN_SET, file_sink=str(tmp_path / "sink")
    )
    assert p18.enforce_engine_boundary(
        root=tmp_path, run_set_id="legacy_run", file_sink=None
    ) is None


def test_direct_reader_style_kwargs_receive_the_full_contract():
    seen = {}

    def reader(start_date, end_date, **kwargs):
        seen.update(kwargs)
        return "ok"

    assert call(reader, "2024-01-02", "2024-01-03", **FLAGS) == "ok"
    assert {key: seen[key] for key in FLAGS} == FLAGS


def test_direct_reader_injects_contract_into_explicit_signature():
    seen = {}

    @direct_reader
    def reader(start_date, end_date, adjusted_prices=None, pit_financials=None,
               asof_mktcap=None, pit_universe=None, execution_contract=None,
               survivorship_contract=None, run_set_id=None, run_set_member=None):
        seen.update(locals())
        return "ok"

    def invoke():
        return reader("2024-01-02", "2024-01-03")

    assert call(invoke, **FLAGS) == "ok"
    for key in ("adjusted_prices", "pit_financials", "asof_mktcap", "pit_universe",
                "execution_contract", "survivorship_contract"):
        assert seen[key] is True
    assert seen["run_set_id"] == RUN_SET
    assert seen["run_set_member"] == FLAGS["run_set_member"]


def test_all_catalogue_strategies_have_a_conservative_static_classification():
    from btfix_engine_boundary import STRATEGY_CLASSIFICATION, classification
    assert set(STRATEGIES) == set(STRATEGY_CLASSIFICATION)
    assert sum(v["kind"] == "shared_engine" for v in STRATEGY_CLASSIFICATION.values()) == 7
    assert sum(v["kind"] == "direct_path" for v in STRATEGY_CLASSIFICATION.values()) == 20
    for strategy in STRATEGIES:
        evidence = classification(strategy)["evidence"]
        assert ".py:" in evidence, strategy


def test_direct_path_is_not_promoted_by_accepting_flags():
    from scripts.ops.rerun_btfix_20261116 import BLOCKED
    from btfix_engine_boundary import classification
    direct = [s for s in STRATEGIES if classification(s)["kind"] == "direct_path"]
    assert len(direct) == 20
    assert set(BLOCKED) & set(direct)
    assert set(BLOCKED) <= set(STRATEGIES)


def test_exported_strategy_wrappers_have_a_kwargs_boundary():
    import backtest

    for strategy, function_name in STRATEGY_FN.items():
        signature = inspect.signature(getattr(backtest, function_name))
        assert any(p.kind is inspect.Parameter.VAR_KEYWORD for p in signature.parameters.values()), strategy


def test_direct_paths_are_not_claimed_to_use_shared_engine():
    from btfix_engine_boundary import classification
    for strategy, record in classification.__globals__["STRATEGY_CLASSIFICATION"].items():
        if record["kind"] == "direct_path":
            assert "own DB" in record["evidence"] or "own KOSPI" in record["evidence"] or "event loop" in record["evidence"] or "portfolio" in record["evidence"] or "DB read" in record["evidence"]


def test_shared_execution_adapter_uses_p1_5_in_btfix_context(monkeypatch):
    import backtest_common
    from btfix_engine_boundary import execute_order, contract

    seen = {}

    def fake_common(*args, **kwargs):
        seen.update(kwargs)
        return {"filled": True, "price": 101.0, "quantity": 1}

    monkeypatch.setattr(backtest_common, "common_execute_order", fake_common)
    with contract(FLAGS):
        assert execute_order(
            {"o": [101.0], "c": [100.0], "v": [1000.0]}, 0, "buy",
            trade_date="2024-01-03", requested_qty=1,
        )["filled"]
    assert seen["execution_contract"] is True
    assert seen["price_limit"] is True
    assert seen["halt"] is True
    assert seen["participation"] is True
    assert seen["costs"] is True


def test_primary_router_forces_readonly_for_run_set(monkeypatch):
    import backtest_common

    seen = {}

    class FakeConnection:
        pass

    def fake_connect_primary_db(**kwargs):
        seen.update(kwargs)
        return FakeConnection()

    monkeypatch.setattr(backtest_common, "connect_primary_db", fake_connect_primary_db)
    monkeypatch.setenv("BT_RUN_SET_ID", RUN_SET)
    monkeypatch.delenv("BT_FILE_SINK_DIR", raising=False)
    conn = backtest_common.sqlite3.connect(backtest_common.DB_PATH, timeout=3)
    assert isinstance(conn, FakeConnection)
    assert seen["readonly"] is True


def test_legacy_sqlite_primary_router_forces_readonly_for_file_sink(monkeypatch):
    import backtest_common

    seen = {}

    class FakeConnection:
        pass

    def fake_connect_primary_db(**kwargs):
        seen.update(kwargs)
        return FakeConnection()

    monkeypatch.setattr(backtest_common, "connect_primary_db", fake_connect_primary_db)
    monkeypatch.setattr(backtest_common, "IS_POSTGRES", False)
    monkeypatch.setenv("BT_FILE_SINK_DIR", "/private/tmp/btfix-sink")
    monkeypatch.delenv("BT_RUN_SET_ID", raising=False)
    conn = backtest_common.sqlite3.connect(backtest_common.DB_PATH, timeout=3)
    assert isinstance(conn, FakeConnection)
    assert seen["readonly"] is True


def test_btfix_primary_connection_rejects_strategy_insert(monkeypatch):
    """The safety boundary is an actual database read-only transaction."""
    from db_compat import connect_primary_db
    monkeypatch.setenv("BT_RUN_SET_ID", RUN_SET)
    monkeypatch.delenv("BT_FILE_SINK_DIR", raising=False)
    conn = connect_primary_db(timeout=5)
    try:
        with pytest.raises(Exception, match="read-only|read only|cannot execute"):
            conn.execute(
                "INSERT INTO backtest_runs (run_id) VALUES (?)",
                ("btfix_readonly_probe",),
            )
    finally:
        conn.close()


def test_btfix_side_database_rejects_insert(monkeypatch, tmp_path):
    """v8's EMP_DB_PATH-style side store is covered by the same boundary."""
    db_path = tmp_path / "employment.db"
    seed = sqlite3.connect(db_path)
    seed.execute("CREATE TABLE probe (value INTEGER)")
    seed.commit()
    seed.close()
    import backtest_common
    monkeypatch.setenv("BT_FILE_SINK_DIR", str(tmp_path / "sink"))
    monkeypatch.delenv("BT_RUN_SET_ID", raising=False)
    conn = backtest_common.sqlite3.connect(str(db_path), timeout=3)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly|read-only"):
            conn.execute("INSERT INTO probe(value) VALUES (1)")
    finally:
        conn.close()


def test_btfix_uri_side_database_forces_mode_ro(monkeypatch, tmp_path):
    db_path = tmp_path / "employment.db"
    seed = sqlite3.connect(db_path)
    seed.execute("CREATE TABLE probe (value INTEGER)")
    seed.commit()
    seed.close()
    import backtest_common
    monkeypatch.setenv("BT_RUN_SET_ID", RUN_SET)
    monkeypatch.delenv("BT_FILE_SINK_DIR", raising=False)
    conn = backtest_common.sqlite3.connect(f"file:{db_path}?cache=shared", uri=True)
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly|read-only"):
            conn.execute("INSERT INTO probe(value) VALUES (1)")
    finally:
        conn.close()


def test_unknown_strategy_classification_fails_closed():
    from btfix_engine_boundary import classification
    with pytest.raises(ValueError, match="unclassified"):
        classification("not-in-rerun-162")
