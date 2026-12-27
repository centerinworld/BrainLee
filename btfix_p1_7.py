"""BT-FIX P1-7 pre-registered strategy-period verdict rule.

This module only evaluates supplied, file-sink evidence.  It does not run a
backtest, query or write production data, change the scheduler, or alter the
historical ST-07b artifact.  The rule is deliberately separate from legacy
retire/reconsider code and is enabled only for the P0/P1 rebase run-set.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

RULE_PATH = Path(__file__).with_name("btfix_p1_7_decision_rule.json")
REBASE_PREFIX = ALLOWED_PREFIXES[0]
RULE_VERSION = "btfix-p1-7-v1"
STATUSES = ("pass", "fail", "insufficient_data", "not_runnable")
STRATEGIES = (
    "composite", "contract_momentum", "deep_recovery", "earnings_conviction",
    "earnings_supply_discovery", "extreme_dd_volume", "golden_cross",
    "high_profit_compound", "low_base_breakout", "megatrend", "minervini",
    "moonshot_turnaround", "recovery", "regime_adaptive", "se_momentum",
    "sector_focus", "turnaround", "v10", "v11", "v12", "v1_value", "v2",
    "v4", "v5", "v8", "v_trend", "vbr",
)
PERIODS = ("20.3~21.11", "21.12~22.10", "22.11~23.10", "23.11~24.12", "24.6~25.5", "25.6~26.3")
REQUIRED_FIELDS = (
    "dsr_probability", "pbo", "cagr_ci_lower", "sharpe_ci_lower", "mdd_ci_lower",
    "random_null_percentile", "trade_count", "coverage", "adv", "strategy_mdd",
)


def enabled(run_set_id: str | None) -> bool:
    return is_allowed(run_set_id)


def enforce(run_set_id: str | None) -> None:
    if not enabled(run_set_id):
        raise ValueError("BT-FIX P1-7 requires an approved BT-FIX run_set_id")


def _canonical_payload(rule: Mapping[str, Any]) -> dict[str, Any]:
    payload = json.loads(json.dumps(rule))
    payload.pop("rule_sha256", None)
    return payload


def _sha256_payload(rule: Mapping[str, Any]) -> str:
    encoded = json.dumps(_canonical_payload(rule), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def load_rule(path: str | Path = RULE_PATH) -> dict[str, Any]:
    rule = json.loads(Path(path).read_text(encoding="utf-8"))
    if rule.get("rule_version") != RULE_VERSION or rule.get("declared_before_results") is not True:
        raise ValueError("P1-7 rule is not pre-registered")
    if rule.get("run_set_prefix") != REBASE_PREFIX or tuple(rule.get("statuses", ())) != STATUSES:
        raise ValueError("P1-7 rule boundary/statuses are not locked")
    expected = _sha256_payload(rule)
    if rule.get("rule_sha256") != expected or expected == "sha256:TO_BE_FILLED":
        raise ValueError("P1-7 rule fingerprint mismatch")
    return rule


def _locked_rule(rule: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return the canonical rule; caller-provided copies may only attest to it."""
    canonical = load_rule()
    if rule is not None:
        supplied = dict(rule)
        if supplied != canonical or _sha256_payload(supplied) != canonical["rule_sha256"]:
            raise ValueError("caller rule differs from the fingerprint-locked P1-7 contract")
    return canonical


def _reason(code: str, detail: str | None = None) -> dict[str, str]:
    return {"code": code, **({"detail": detail} if detail else {})}


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _strict_bool(value: Any) -> bool | None:
    """Accept JSON booleans only; strings must never become truthy flags."""
    return value if isinstance(value, bool) else None


def _in_domain(value: float | None, *, lower: float | None = None,
               upper: float | None = None) -> bool:
    if value is None:
        return False
    return ((lower is None or value >= lower)
            and (upper is None or value <= upper))


def _benchmark_ci_lower(value: Any) -> float | None:
    if not isinstance(value, Mapping):
        return None
    candidate = value.get("ci_lower")
    if candidate is None and isinstance(value.get("cagr_ci"), Mapping):
        candidate = value["cagr_ci"].get("lower")
    return _finite_number(candidate)


def _benchmark_mdd(value: Any) -> float | None:
    if isinstance(value, Mapping):
        return _finite_number(value.get("mdd"))
    return _finite_number(value)


def _valid_decimal_drawdown(value: Any, *, lower: float, upper: float) -> float | None:
    """Return a benchmark MDD only on the locked decimal drawdown scale."""
    number = _benchmark_mdd(value)
    return number if _in_domain(number, lower=lower, upper=upper) else None


def _normalise_benchmarks(evidence: Mapping[str, Any], rule: Mapping[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    """Normalize P0-4 names and reject ambiguous or malformed benchmark maps."""
    source = evidence.get("benchmark_excess")
    if source is None:
        source = evidence.get("benchmarks")
    if not isinstance(source, Mapping):
        return {}, list(rule["required_benchmarks"]), []
    aliases = rule.get("benchmark_aliases", {})
    normalised: dict[str, Any] = {}
    invalid: list[str] = []
    for name in sorted(source, key=lambda item: str(item)):
        value = source[name]
        if not isinstance(name, str):
            invalid.append(str(name))
            continue
        canonical = aliases.get(name, name)
        if canonical in normalised:
            # Alias/canonical pairs are ambiguous even when their values match.
            invalid.append(f"collision:{canonical}")
            continue
        normalised[canonical] = value
        if _benchmark_ci_lower(value) is None:
            invalid.append(canonical)
    missing = [name for name in rule["required_benchmarks"] if name not in normalised]
    return normalised, missing, sorted(set(invalid))


def evaluate_cell(evidence: Mapping[str, Any], *, rule: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return one auditable verdict; missing evidence never becomes a fail."""
    rule = _locked_rule(rule)
    strategy, period = str(evidence.get("strategy", "")), str(evidence.get("period", ""))
    reasons: list[dict[str, str]] = []
    if (_strict_bool(evidence.get("runnable")) is not True
            or _strict_bool(evidence.get("contract_boundary_enforced")) is not True
            or not enabled(evidence.get("run_set_id"))):
        reasons.append(_reason("not_runnable_hard_gate", "rebase run-set or engine-boundary contract is absent"))
        return {"strategy": strategy, "period": period, "verdict": "not_runnable", "reasons": reasons}
    if _strict_bool(evidence.get("data_complete")) is not True:
        reasons.append(_reason("insufficient_required_evidence", "data_complete=false"))
    if _strict_bool(evidence.get("fixed_oos_complete")) is not True:
        reasons.append(_reason("fixed_oos_incomplete"))
    if _strict_bool(evidence.get("benchmark_coverage_ok")) is not True:
        reasons.append(_reason("benchmark_coverage_incomplete"))
    missing = [field for field in REQUIRED_FIELDS if field not in evidence or evidence[field] is None]
    invalid = [field for field in REQUIRED_FIELDS if field in evidence and evidence[field] is not None
               and _finite_number(evidence[field]) is None]
    numeric_for_domain = {field: _finite_number(evidence.get(field)) for field in REQUIRED_FIELDS}
    domain_bounds = {
        "dsr_probability": (0.0, 1.0), "pbo": (0.0, 1.0),
        "random_null_percentile": (0.0, 100.0), "trade_count": (0.0, None),
        "coverage": (0.0, 1.0), "adv": (0.0, None), "strategy_mdd": (-1.0, 0.0),
    }
    invalid.extend(field for field, (lower, upper) in domain_bounds.items()
                   if field not in invalid and field in evidence and evidence[field] is not None
                   and not _in_domain(numeric_for_domain[field], lower=lower, upper=upper))
    if invalid:
        reasons.append(_reason("invalid_metric", ",".join(invalid)))
    if missing:
        reasons.append(_reason("missing_metric", ",".join(missing)))
    benchmarks, missing_benchmarks, invalid_benchmarks = _normalise_benchmarks(evidence, rule)
    if missing_benchmarks:
        reasons.append(_reason("benchmark_coverage_incomplete", ",".join(missing_benchmarks)))
    if invalid_benchmarks:
        reasons.append(_reason("invalid_benchmark_metric", ",".join(invalid_benchmarks)))
    benchmark_mdd = evidence.get("benchmark_mdd")
    missing_mdd_benchmarks: list[str] = []
    invalid_mdd_benchmarks: list[str] = []
    mdd_domain = rule["interpretation"]["benchmark_mdd_domain"]
    if not isinstance(benchmark_mdd, Mapping):
        missing_mdd_benchmarks = list(rule["required_benchmarks"])
    else:
        for name in rule["required_benchmarks"]:
            if name not in benchmark_mdd:
                missing_mdd_benchmarks.append(name)
            elif _valid_decimal_drawdown(benchmark_mdd[name], lower=mdd_domain[0], upper=mdd_domain[1]) is None:
                invalid_mdd_benchmarks.append(name)
    if missing_mdd_benchmarks:
        reasons.append(_reason("benchmark_mdd_incomplete", ",".join(missing_mdd_benchmarks)))
    if invalid_mdd_benchmarks:
        reasons.append(_reason("invalid_benchmark_mdd", ",".join(invalid_mdd_benchmarks)))
    if reasons:
        return {"strategy": strategy, "period": period, "verdict": "insufficient_data", "reasons": reasons}

    thresholds = rule["thresholds"]
    numeric = {field: _finite_number(evidence[field]) for field in REQUIRED_FIELDS}
    # The checks above make these non-optional; keeping the explicit guard here
    # makes the fail-closed property robust if the required-field list changes.
    if any(value is None for value in numeric.values()):
        return {"strategy": strategy, "period": period, "verdict": "insufficient_data",
                "reasons": [_reason("invalid_metric", "non-finite or non-numeric evidence")]}
    checks = {
        "dsr_below_threshold": numeric["dsr_probability"] >= thresholds["min_dsr_probability"],
        "pbo_above_threshold": numeric["pbo"] <= thresholds["max_pbo"],
        "cagr_ci_lower_nonpositive": numeric["cagr_ci_lower"] >= thresholds["min_cagr_ci_lower"],
        "sharpe_ci_lower_nonpositive": numeric["sharpe_ci_lower"] >= thresholds["min_sharpe_ci_lower"],
        "mdd_ci_lower_below_tolerance": numeric["mdd_ci_lower"] >= thresholds["min_mdd_ci_lower"],
        "benchmark_excess_ci_lower_nonpositive": all(
            _benchmark_ci_lower(benchmarks[name]) >= thresholds["min_excess_ci_lower"]
            for name in rule["required_benchmarks"]
        ),
        "random_null_percentile_below_threshold": numeric["random_null_percentile"] >= thresholds["min_random_null_percentile"],
        "minimum_trades": numeric["trade_count"] >= thresholds["min_trades"],
        "coverage_below_threshold": numeric["coverage"] >= thresholds["min_coverage"],
        "adv_below_threshold": numeric["adv"] >= thresholds["min_adv"],
        "benchmark_relative_mdd": all(
            numeric["strategy_mdd"] >= _benchmark_mdd(benchmark_mdd[name]) - thresholds["max_mdd_underperformance"]
            for name in rule["required_benchmarks"]
        ),
        "budget_or_multiple_testing_failure": _strict_bool(evidence.get("budget_ok")) is True,
    }
    if _strict_bool(evidence.get("budget_ok")) is None:
        return {"strategy": strategy, "period": period, "verdict": "insufficient_data",
                "reasons": [_reason("missing_metric", "budget_ok")],
                "checks": checks, "active_median_descriptive": evidence.get("active_median")}
    reasons.extend(_reason(name) for name, passed in checks.items() if not passed)
    verdict = "pass" if not reasons else "fail"
    return {"strategy": strategy, "period": period, "verdict": verdict, "reasons": reasons,
            "checks": checks, "active_median_descriptive": evidence.get("active_median")}


def evaluate_strategy(cells: Iterable[Mapping[str, Any]], strategy: str,
                      *, rule: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Aggregate six period cells under the locked four-block/holdout rule."""
    rule = _locked_rule(rule)
    by_period = {str(cell.get("period")): cell for cell in cells
                 if str(cell.get("strategy")) == strategy}
    results = []
    for period in PERIODS:
        cell = by_period.get(period)
        if cell is None:
            results.append({"strategy": strategy, "period": period,
                            "verdict": "not_runnable",
                            "reasons": [_reason("period_missing")]})
        else:
            results.append(evaluate_cell(cell, rule=rule))
    aggregate = rule["strategy_aggregate"]
    block_results: dict[str, str] = {}
    block_reasons: list[dict[str, str]] = []
    for block_name, block_periods in aggregate["confirmation_blocks"].items():
        members = [next(result for result in results if result["period"] == period)
                   for period in block_periods]
        verdicts = {member["verdict"] for member in members}
        if any(verdict in {"not_runnable", "insufficient_data"} for verdict in verdicts):
            block_results[block_name] = "insufficient_data"
            block_reasons.append(_reason("confirmation_block_incomplete", block_name))
        elif all(verdict == "pass" for verdict in verdicts):
            block_results[block_name] = "pass"
        else:
            block_results[block_name] = "fail"
    holdout_period = aggregate["forward_holdout_period"]
    holdout = next(result for result in results if result["period"] == holdout_period)
    pass_blocks = sum(value == "pass" for value in block_results.values())
    complete_blocks = sum(value in {"pass", "fail"} for value in block_results.values())
    if complete_blocks < len(block_results) or holdout["verdict"] in {"not_runnable", "insufficient_data"}:
        verdict = "reconsider"
        reasons = block_reasons + [_reason("forward_holdout_incomplete")]
    elif pass_blocks == len(block_results) and holdout["verdict"] == "pass":
        verdict = "keep"
        reasons = []
    elif pass_blocks <= aggregate["retire_max_passing_blocks"]:
        verdict = "retire"
        reasons = block_reasons + [_reason("four_block_falsification")]
    else:
        verdict = "reconsider"
        reasons = block_reasons + [_reason("four_block_mixed_evidence")]
    return {"strategy": strategy, "verdict": verdict, "reasons": reasons,
            "period_results": results, "confirmation_blocks": block_results,
            "forward_holdout": holdout, "passing_blocks": pass_blocks,
            "active_median_role": "descriptive_only"}


def evaluate_matrix(cells: Iterable[Mapping[str, Any]], run_set_id: str, *, rule: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Map exactly 27×6 keys, filling absent cells as not-runnable."""
    enforce(run_set_id)
    rule = _locked_rule(rule)
    supplied: dict[tuple[str, str], Mapping[str, Any]] = {}
    duplicates: list[tuple[str, str]] = []
    mismatched_run_sets: list[tuple[str, str]] = []
    for cell in cells:
        key = (str(cell.get("strategy")), str(cell.get("period")))
        if key in supplied:
            duplicates.append(key)
        if cell.get("run_set_id") != run_set_id:
            mismatched_run_sets.append(key)
        supplied[key] = cell
    if duplicates:
        raise ValueError("P1-7 duplicate strategy-period cells: " + repr(sorted(set(duplicates))[:3]))
    if mismatched_run_sets:
        raise ValueError("P1-7 cell run_set_id does not match matrix run_set_id: " + repr(sorted(set(mismatched_run_sets))[:3]))
    expected = {(strategy, period) for strategy in STRATEGIES for period in PERIODS}
    unknown = sorted(set(supplied) - expected)
    if unknown:
        raise ValueError("P1-7 supplied unknown strategy-period keys: " + repr(unknown[:3]))
    results = []
    for strategy in STRATEGIES:
        for period in PERIODS:
            cell = supplied.get((strategy, period))
            if cell is None:
                cell = {"strategy": strategy, "period": period, "runnable": False, "run_set_id": run_set_id}
            results.append(evaluate_cell(cell, rule=rule))
    counts = {status: sum(result["verdict"] == status for result in results) for status in STATUSES}
    strategy_verdicts = {
        strategy: evaluate_strategy(
            [cell for cell in supplied.values() if str(cell.get("strategy")) == strategy],
            strategy, rule=rule,
        )
        for strategy in STRATEGIES
    }
    return {"rule_version": rule["rule_version"], "rule_sha256": rule["rule_sha256"],
            "run_set_id": run_set_id, "expected_cells": len(expected), "observed_cells": len(supplied),
            "results": results, "counts": counts,
            "strategy_verdicts": strategy_verdicts,
            "active_median_role": "descriptive_only"}
