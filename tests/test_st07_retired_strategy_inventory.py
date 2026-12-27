import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("st07", ROOT / "scripts/ops/build_retired_strategy_inventory_20261118.py")
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def test_fixture_is_complete_sorted_and_side_effect_free():
    source = ROOT / "tests/fixtures/st07_catalog.json"
    rows, label, digest = MOD.load_catalog(source, ROOT)
    inv = MOD.build(rows, label, digest)
    assert [x["strategy_key"] for x in inv["strategies"]] == ["a_data", "m_perf", "n_unknown", "z_overfit"]
    assert {x["retest_class"] for x in inv["strategies"]} == {"data_error", "poor_performance", "overfitting", "unclassified"}
    assert inv["side_effects"] == {"db_writes": 0, "backtest_executions": 0, "external_calls": 0}


def test_duplicate_identity_rejected():
    rows = [{"strategy_key": "x", "status": "retired", "reason": "r", "source_record": "s"}] * 2
    with pytest.raises(MOD.InventoryError, match="duplicate"):
        MOD.build(rows, "fixture", "x")


def test_missing_evidence_fails_closed():
    row = {"strategy_key": "x", "status": "retired", "reason": "unknown", "source_record": "s"}
    inv = MOD.build([row], "fixture", "x")
    assert inv["strategies"][0]["retest_class"] == "unclassified"


def test_conflicting_evidence_rejected():
    row = {"strategy_key": "x", "status": "retired", "reason": "r", "source_record": "s",
           "evidence": [{"class": "data_error"}, {"class": "overfitting"}]}
    with pytest.raises(MOD.InventoryError, match="conflicting"):
        MOD.build([row], "fixture", "x")


def test_hash_and_json_are_deterministic():
    source = ROOT / "tests/fixtures/st07_catalog.json"
    rows, label, digest = MOD.load_catalog(source, ROOT)
    a = MOD.build(rows, label, digest)
    b = MOD.build(rows, label, digest)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert digest == MOD.sha256_bytes(source.read_bytes())
