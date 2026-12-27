import copy
import json
from pathlib import Path

import pytest

import btfix_p1_7 as p17


def _base(strategy="minervini", period="20.3~21.11"):
    return {
        "strategy": strategy, "period": period, "run_set_id": "rs_20261115_rebase_fixture",
        "runnable": True, "contract_boundary_enforced": True, "data_complete": True,
        "fixed_oos_complete": True, "benchmark_coverage_ok": True,
        "dsr_probability": .99, "pbo": .10,
        "cagr_ci_lower": .02, "sharpe_ci_lower": .01, "mdd_ci_lower": -.20,
        "strategy_mdd": -.20,
        "benchmark_excess": {name: {"ci_lower": .01} for name in ("KOSPI", "KOSDAQ", "equal_weight_pit")},
        "benchmark_mdd": {name: -.20 for name in ("KOSPI", "KOSDAQ", "equal_weight_pit")},
        "random_null_percentile": 99.0, "trade_count": 20, "coverage": 1.0, "adv": 1.0,
        "budget_ok": True, "active_median": {"return_pct": 1.0},
    }


def test_rule_is_fingerprinted_and_pre_registered():
    rule = p17.load_rule()
    assert rule["declared_before_results"] is True
    assert rule["rule_sha256"] == p17._sha256_payload(rule)


def test_four_verdict_branches_are_explicit():
    assert p17.evaluate_cell(_base())["verdict"] == "pass"
    failed = _base(); failed["pbo"] = .9
    assert p17.evaluate_cell(failed)["verdict"] == "fail"
    incomplete = _base(); incomplete["benchmark_excess"] = {"KOSPI": {"ci_lower": .1}}
    assert p17.evaluate_cell(incomplete)["verdict"] == "insufficient_data"
    blocked = _base(); blocked["runnable"] = False
    assert p17.evaluate_cell(blocked)["verdict"] == "not_runnable"


def test_p0_4_equal_weight_alias_and_0_to_100_percentile_are_locked():
    cell = _base()
    cell["benchmark_excess"]["equal_weight"] = cell["benchmark_excess"].pop("equal_weight_pit")
    cell["random_null_percentile"] = 90.0
    assert p17.evaluate_cell(cell)["verdict"] == "fail"
    cell["random_null_percentile"] = 95.0
    assert p17.evaluate_cell(cell)["verdict"] == "pass"


def test_boundary_or_fixed_oos_flags_cannot_be_inferred_from_metrics():
    cell = _base(); cell["contract_boundary_enforced"] = False
    assert p17.evaluate_cell(cell)["verdict"] == "not_runnable"
    cell = _base(); cell["fixed_oos_complete"] = False
    assert p17.evaluate_cell(cell)["verdict"] == "insufficient_data"


def test_missing_metrics_never_become_performance_fail():
    cell = _base(); cell.pop("sharpe_ci_lower")
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any(reason["code"] == "missing_metric" for reason in result["reasons"])


def test_matrix_maps_all_162_cells_and_fills_missing_as_not_runnable():
    result = p17.evaluate_matrix([_base()], "rs_20261115_rebase_fixture")
    assert result["expected_cells"] == 162
    assert result["observed_cells"] == 1
    assert len(result["results"]) == 162
    assert result["counts"]["pass"] == 1
    assert result["counts"]["not_runnable"] == 161
    assert set(result["strategy_verdicts"]) == set(p17.STRATEGIES)
    assert result["strategy_verdicts"]["minervini"]["verdict"] == "reconsider"


def test_active_median_is_not_a_gate():
    cell = _base(); cell["active_median"] = {"return_pct": 999999}
    assert p17.evaluate_cell(cell)["verdict"] == "pass"


def test_non_rebase_run_set_is_rejected():
    with pytest.raises(ValueError, match="P1-7"):
        p17.evaluate_matrix([], "rs_20261115_retired_reval")


def test_caller_rule_must_equal_fingerprint_locked_contract():
    altered = p17.load_rule()
    altered["thresholds"]["max_pbo"] = 0.99
    with pytest.raises(ValueError, match="fingerprint-locked"):
        p17.evaluate_cell(_base(), rule=altered)


def test_matrix_rejects_duplicate_and_mismatched_run_set_cells():
    cell = _base()
    with pytest.raises(ValueError, match="duplicate"):
        p17.evaluate_matrix([cell, copy.deepcopy(cell)], cell["run_set_id"])
    mismatched = copy.deepcopy(cell)
    mismatched["run_set_id"] = "rs_20261115_rebase_other"
    with pytest.raises(ValueError, match="does not match"):
        p17.evaluate_matrix([mismatched], cell["run_set_id"])


@pytest.mark.parametrize("field,value", [
    ("dsr_probability", float("nan")),
    ("pbo", float("inf")),
    ("trade_count", "not-a-number"),
])
def test_non_finite_or_malformed_metrics_are_insufficient_data(field, value):
    cell = _base(); cell[field] = value
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any(reason["code"] == "invalid_metric" for reason in result["reasons"])


def test_malformed_benchmark_is_insufficient_data_not_exception():
    cell = _base()
    cell["benchmark_excess"]["KOSPI"] = {"ci_lower": "bad"}
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any(reason["code"] == "invalid_benchmark_metric" for reason in result["reasons"])


@pytest.mark.parametrize("field", ["runnable", "contract_boundary_enforced", "budget_ok"])
def test_string_booleans_are_not_truthy_contract_flags(field):
    cell = _base(); cell[field] = "false"
    result = p17.evaluate_cell(cell)
    assert result["verdict"] in {"not_runnable", "insufficient_data"}
    assert result["verdict"] != "pass"


@pytest.mark.parametrize("field,value", [
    ("dsr_probability", 1.01),
    ("pbo", -0.01),
    ("random_null_percentile", 100.01),
])
def test_bounded_metrics_outside_domain_are_insufficient_data(field, value):
    cell = _base(); cell[field] = value
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any(reason["code"] == "invalid_metric" for reason in result["reasons"])


def test_missing_budget_is_insufficient_data_but_false_budget_is_fail():
    missing = _base(); missing.pop("budget_ok")
    assert p17.evaluate_cell(missing)["verdict"] == "insufficient_data"
    failed = _base(); failed["budget_ok"] = False
    assert p17.evaluate_cell(failed)["verdict"] == "fail"


def test_malformed_extra_benchmark_is_insufficient_data_not_exception():
    cell = _base(); cell["benchmark_excess"]["EXTRA"] = {"ci_lower": "bad"}
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any(reason["code"] == "invalid_benchmark_metric" for reason in result["reasons"])


def test_alias_and_canonical_benchmark_collision_is_rejected_deterministically():
    cell = _base()
    cell["benchmark_excess"]["equal_weight"] = {"ci_lower": .02}
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any("collision:equal_weight_pit" in reason.get("detail", "")
               for reason in result["reasons"])


def test_absolute_mdd_pass_can_fail_benchmark_relative_mdd_gate():
    cell = _base()
    cell["strategy_mdd"] = -.20
    cell["benchmark_mdd"]["KOSPI"] = -.10
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "fail"
    assert result["checks"]["mdd_ci_lower_below_tolerance"] is True
    assert result["checks"]["benchmark_relative_mdd"] is False
    assert any(reason["code"] == "benchmark_relative_mdd" for reason in result["reasons"])


def test_impossible_benchmark_mdd_is_insufficient_data():
    cell = _base()
    cell["benchmark_mdd"]["KOSPI"] = -2.0
    result = p17.evaluate_cell(cell)
    assert result["verdict"] == "insufficient_data"
    assert any(reason["code"] == "invalid_benchmark_mdd" for reason in result["reasons"])


def _strategy_cells(strategy="minervini"):
    return [_base(strategy=strategy, period=period) for period in p17.PERIODS]


def test_strategy_aggregate_keep_requires_four_blocks_and_forward_holdout():
    result = p17.evaluate_strategy(_strategy_cells(), "minervini")
    assert result["verdict"] == "keep"
    assert result["passing_blocks"] == 4
    assert result["forward_holdout"]["verdict"] == "pass"


def test_strategy_aggregate_retire_is_four_block_falsification():
    cells = _strategy_cells()
    for cell in cells[:4]:
        cell["pbo"] = .90
    result = p17.evaluate_strategy(cells, "minervini")
    assert result["verdict"] == "retire"
    assert result["passing_blocks"] == 0
    assert any(reason["code"] == "four_block_falsification" for reason in result["reasons"])


def test_strategy_aggregate_reconsider_is_mixed_four_block_evidence():
    cells = _strategy_cells()
    for cell in cells[:2]:
        cell["pbo"] = .90
    result = p17.evaluate_strategy(cells, "minervini")
    assert result["verdict"] == "reconsider"
    assert result["passing_blocks"] == 2
    assert any(reason["code"] == "four_block_mixed_evidence" for reason in result["reasons"])
