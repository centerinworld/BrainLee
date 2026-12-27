"""Read-only search/selection validity statistics for BT-FIX P0-3."""
from __future__ import annotations

import hashlib
import itertools
import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from btfix_runsets import ALLOWED_PREFIXES, is_allowed

import numpy as np
from scipy.stats import kurtosis, norm, skew

REBASE_PREFIX = ALLOWED_PREFIXES[0]
CONFIG_PATH = Path(__file__).with_name("btfix_p0_3_config.json")
REGISTRATION_PATH = Path(__file__).with_name("btfix_p0_3_registration.json")
REGISTRATION_SHA256_PATH = Path(__file__).with_name("btfix_p0_3_registration.sha256")
FAMILY_REGISTRY_PATH = Path(__file__).with_name("btfix_p0_3_family_registry.json")
CONFIG_FINGERPRINT = "sha256:aa406d722137ee05aaaa6c3ddc91b78a6dd1ccab229e10674cff8de7ec9df75d"
REGISTRATION_ARTIFACT_SHA256 = "sha256:cd6bec3fd5f71f4877476fb22f308d0a911489b89573f6e67fe0c7a8cddbbaa1"
FAMILY_REGISTRY_SHA256 = "sha256:9837b3b6533605e85c46b9ecc8de9b8186d31560cd84c9f0e65436937ec0a5b8"
IDENTITY_FIELDS = ("hypothesis_id", "parameter_hash", "exit_policy_hash", "universe_hash", "benchmark_hash", "seed_group")
N_EFF_FORMULA_VERSION = "identity-family-v1"
FAMILY_REGISTRY_VERSION = "deterministic-identity-v1"


def enabled(run_set_id: str | None) -> bool:
    return is_allowed(run_set_id)


def enforce(run_set_id: str | None) -> None:
    if not enabled(run_set_id):
        raise ValueError("BT-FIX P0-3 requires an approved BT-FIX run_set_id")


def _config_payload(config: Mapping[str, Any]) -> dict[str, Any]:
    payload = json.loads(json.dumps(config))
    payload.pop("config_fingerprint", None)
    registration = payload.get("registration", {})
    registration.pop("artifact_sha256", None)
    registration.pop("artifact_path", None)
    return payload


def _sha256_json(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _config_fingerprint(config: Mapping[str, Any]) -> str:
    payload = {key: value for key, value in config.items() if key != "config_fingerprint"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _file_sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_registration(config: Mapping[str, Any]) -> None:
    registration = config.get("registration", {})
    if registration.get("declared_before_results") is not True:
        raise ValueError("pre-result registration is not declared")
    if registration.get("artifact_sha256") != REGISTRATION_ARTIFACT_SHA256:
        raise ValueError("registration artifact hash is not locked")
    if _file_sha256(REGISTRATION_PATH) != REGISTRATION_ARTIFACT_SHA256:
        raise ValueError("registration artifact hash mismatch")
    if REGISTRATION_SHA256_PATH.read_text(encoding="utf-8").strip() != REGISTRATION_ARTIFACT_SHA256:
        raise ValueError("registration sidecar hash mismatch")
    artifact = json.loads(REGISTRATION_PATH.read_text(encoding="utf-8"))
    if artifact.get("config_payload_sha256") != _sha256_json(_config_payload(config)):
        raise ValueError("registration does not hash the loaded config and windows")
    if _file_sha256(FAMILY_REGISTRY_PATH) != FAMILY_REGISTRY_SHA256:
        raise ValueError("family registry artifact hash mismatch")


def load_config(path: str | Path = CONFIG_PATH) -> dict[str, Any]:
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    registration = config.get("registration", {})
    if (not config.get("config_version") or not config.get("walk_forward") or not registration.get("registration_id")
            or not registration.get("selection_lock")
            or config.get("family_registry", {}).get("version") != FAMILY_REGISTRY_VERSION):
        raise ValueError("P0-3 config must declare version and fixed walk-forward windows")
    if _config_fingerprint(config) != CONFIG_FINGERPRINT:
        raise ValueError("P0-3 config fingerprint does not match the registered contract")
    _verify_registration(config)
    return config


def _locked_config(config: Mapping[str, Any] | None) -> dict[str, Any]:
    canonical = load_config()
    if config is not None and dict(config) != canonical:
        raise ValueError("caller config differs from the registered P0-3 contract")
    return canonical


def _matrix(values: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim != 2 or not array.size or array.shape[1] < 2 or not np.isfinite(array).all():
        raise ValueError("trial returns must be a non-empty finite 2-D array with two observations")
    return array


def trial_sharpes(trial_returns: Sequence[Sequence[float]] | np.ndarray, periods_per_year: int = 252) -> np.ndarray:
    values = _matrix(trial_returns)
    std = values.std(axis=1, ddof=1)
    return np.divide(values.mean(axis=1) * math.sqrt(periods_per_year), std, out=np.zeros(values.shape[0]), where=std > 0)


def _array_participation_ratio(values: np.ndarray) -> float:
    corr = np.atleast_2d(np.nan_to_num(np.corrcoef(values), nan=0.0, posinf=0.0, neginf=0.0))
    np.fill_diagonal(corr, 1.0)
    eigenvalues = np.clip(np.linalg.eigvalsh(corr), 0.0, None)
    denominator = float(np.square(eigenvalues).sum())
    return 1.0 if denominator == 0 else float(np.clip(np.square(eigenvalues.sum()) / denominator, 1.0, values.shape[0]))


def candidate_identity(row: Mapping[str, Any]) -> tuple[str, ...]:
    missing = [field for field in IDENTITY_FIELDS if row.get(field) in (None, "")]
    if missing:
        raise ValueError("candidate identity missing: " + ",".join(missing))
    return tuple(str(row[field]) for field in IDENTITY_FIELDS)


def _family_registry() -> dict[str, Any]:
    payload = json.loads(FAMILY_REGISTRY_PATH.read_text(encoding="utf-8"))
    if payload.get("version") != FAMILY_REGISTRY_VERSION:
        raise ValueError("family registry version is not locked")
    return payload


def registered_family_id(identity: tuple[str, ...], family_key: Sequence[str] | None = None,
                         *, strategy: str | None = None) -> str:
    """Return the family ID only when the strategy is in the locked registry."""
    if not strategy:
        raise ValueError("strategy is required to resolve a registered family")
    registry = _family_registry().get("strategies", {})
    entry = registry.get(str(strategy))
    if entry is None:
        raise ValueError(f"strategy is not registered: {strategy}")
    key = tuple(str(value) for value in entry["family_key"])
    if family_key is not None and tuple(str(value) for value in family_key) != key:
        raise ValueError("family_key differs from the pre-registered family registry")
    return "family:" + hashlib.sha256("|".join(key).encode()).hexdigest()


def identity_n_eff(rows: Sequence[Mapping[str, Any]], trial_budget: int) -> dict[str, Any]:
    identities = [candidate_identity(row) for row in rows]
    families = set()
    invalid_family_labels = []
    for index, (row, identity) in enumerate(zip(rows, identities)):
        supplied_key = row.get("family_key")
        if supplied_key is not None and (not isinstance(supplied_key, (list, tuple)) or not supplied_key):
            raise ValueError("family_key must be a non-empty pre-registered sequence")
        strategy = row.get("strategy")
        expected = registered_family_id(identity, supplied_key, strategy=strategy)
        supplied = row.get("family_id")
        if supplied in (None, ""):
            supplied = expected
        if str(supplied) != expected:
            invalid_family_labels.append({"row": index, "supplied": str(supplied), "expected": expected})
        families.add(str(supplied))
    if invalid_family_labels:
        raise ValueError("family_id is not bound to the pre-registered identity registry")
    return {"raw_evaluations": len(rows), "unique_candidates": len(set(identities)), "clusters": len(families),
            "N_eff": float(len(families)), "formula_version": N_EFF_FORMULA_VERSION,
            "formula": "N_eff = unique(pre_registered_identity_family(identity)); identity = unique(hypothesis_id,parameter_hash,exit_policy_hash,universe_hash,benchmark_hash,seed_group)",
            "identity_fields": list(IDENTITY_FIELDS), "trial_budget": int(trial_budget),
            "family_registry_version": FAMILY_REGISTRY_VERSION, "family_registry_sha256": FAMILY_REGISTRY_SHA256,
            "correlation_rule": "only the immutable pre-registered family_key may collapse candidates; returns never choose families"}


def effective_n(values: Sequence[Sequence[float]] | Sequence[Mapping[str, Any]] | np.ndarray) -> float:
    """Identity-family N_eff for trial rows; PR for array-only utility."""
    if isinstance(values, np.ndarray) or (values and isinstance(values[0], (list, tuple, np.ndarray))):
        return _array_participation_ratio(_matrix(values))
    return identity_n_eff(list(values), trial_budget=len(values))["N_eff"]


def count_trials(trial_returns: Sequence[Sequence[float]] | np.ndarray) -> dict[str, float | int]:
    values = _matrix(trial_returns)
    return {"N": int(values.shape[0]), "N_eff": _array_participation_ratio(values)}


def _psr_from_period_sharpe(sharpe: float, observations: int, benchmark: float, skewness: float, kurtosis_value: float) -> float:
    variance = 1.0 - skewness * sharpe + ((kurtosis_value - 1.0) / 4.0) * sharpe ** 2
    denominator = math.sqrt(max(variance, 0.0) / max(observations - 1, 1))
    if denominator == 0:
        return 1.0 if sharpe > benchmark else 0.5
    return float(norm.cdf((sharpe - benchmark) / denominator))


def probabilistic_sharpe_ratio(sharpe: float, observations: int, *, benchmark_sharpe: float = 0.0,
                               skewness: float = 0.0, kurtosis_value: float = 3.0, periods_per_year: int = 1) -> float:
    if observations < 2:
        raise ValueError("at least two observations are required")
    scale = math.sqrt(periods_per_year)
    return _psr_from_period_sharpe(sharpe / scale, observations, benchmark_sharpe / scale, skewness, kurtosis_value)


def _return_moments(values: np.ndarray) -> tuple[float, float]:
    flattened = np.asarray(values, dtype=float).ravel()
    if float(np.std(flattened)) <= np.finfo(float).eps * max(1.0, abs(float(np.mean(flattened)))):
        return 0.0, 3.0
    skewness = float(skew(flattened, bias=False))
    kurtosis_value = float(kurtosis(flattened, fisher=False, bias=False))
    # A constant synthetic path has no identifiable higher moments.  The
    # Gaussian limiting values keep the PSR/DSR output finite and explicit.
    return (0.0 if not math.isfinite(skewness) else skewness,
            3.0 if not math.isfinite(kurtosis_value) else kurtosis_value)


def deflated_sharpe_ratio(sharpes: Sequence[float], observations: int, *, skewness: float = 0.0,
                          kurtosis_value: float = 3.0, benchmark_sharpe: float = 0.0,
                          n_eff: float | None = None, periods_per_year: int = 252,
                          selected_returns: Sequence[float] | np.ndarray | None = None) -> dict[str, float | int | str]:
    """Bailey--López de Prado DSR = PSR(SR*), using all trial Sharpes.

    Public Sharpes are annualized.  SR* is estimated from the cross-trial
    standard deviation in per-observation units and the Euler/Gaussian
    order-statistic approximation.  PSR(SR*) then uses T, skew, and Pearson
    kurtosis.  N_eff=1 is the documented no-selection limit SR*=0.
    """
    values = np.asarray(sharpes, dtype=float)
    if values.ndim != 1 or len(values) == 0 or not np.isfinite(values).all() or observations < 2:
        raise ValueError("sharpes must be finite and observations must be at least two")
    scale = math.sqrt(periods_per_year)
    per_observation = values / scale
    winner = float(np.max(per_observation))
    trials = max(1.0, float(n_eff if n_eff is not None else len(values)))
    dispersion = float(np.std(per_observation, ddof=1)) if len(values) > 1 else 0.0
    benchmark = float(benchmark_sharpe) / scale
    if trials == 1.0:
        expected_max = 0.0
    else:
        gamma = 0.5772156649015329
        z = ((1.0 - gamma) * norm.ppf(1.0 - 1.0 / trials)
             + gamma * norm.ppf(1.0 - 1.0 / (trials * math.e)))
        expected_max = dispersion * z
    if selected_returns is not None:
        selected = np.asarray(selected_returns, dtype=float)
        if selected.ndim != 1 or len(selected) != observations or not np.isfinite(selected).all():
            raise ValueError("selected_returns must be a finite vector with length observations")
        skewness, kurtosis_value = _return_moments(selected)
    # SR* is the benchmark plus the expected selection uplift.  This is the
    # Bailey--López de Prado DSR/PSR null; the benchmark is not a decorative
    # argument and is expressed in the same per-observation units.
    threshold = benchmark + expected_max
    probability = _psr_from_period_sharpe(winner, observations, threshold, skewness, kurtosis_value)
    return {"winner_sharpe": float(np.max(values)), "winner_sharpe_per_observation": winner, "N": int(len(values)),
            "N_eff": trials, "sharpe_dispersion_per_observation": dispersion,
            "benchmark_sharpe": float(benchmark_sharpe), "expected_max_sharpe_per_observation": threshold,
            "expected_max_sharpe": threshold * scale, "selection_uplift_sharpe": expected_max * scale,
            "dsr_probability": probability, "selected_skewness": skewness,
            "selected_pearson_kurtosis": kurtosis_value,
            "method": "bailey_lopez_de_prado_dsr_psr_sr_star"}


def selection_adjusted_sharpe_probability(sharpe: float, trial_sharpes: Sequence[float],
                                          observations: int, *, n_eff: float | None = None,
                                          selected_returns: Sequence[float] | np.ndarray | None = None,
                                          periods_per_year: int = 252) -> dict[str, float]:
    """DSR null probability for one cell inside a multi-trial search.

    ``deflated_sharpe_ratio`` scores the *winner* of the supplied trial set.
    A P1-7 verdict needs the same selection-adjusted statistic for the cell
    being evaluated, so this helper keeps the DSR/SR* threshold (dispersion
    of all trial Sharpes x the Euler expected-maximum factor) and applies it
    to the supplied cell Sharpe.  It never chooses the trial set from the
    cell's own returns.
    """
    values = np.asarray(trial_sharpes, dtype=float)
    if values.ndim != 1 or len(values) == 0 or not np.isfinite(values).all() or observations < 2:
        raise ValueError("sharpes must be finite and observations must be at least two")
    if not math.isfinite(float(sharpe)):
        raise ValueError("cell sharpe must be finite")
    scale = math.sqrt(periods_per_year)
    per_observation = values / scale
    trials = max(1.0, float(n_eff if n_eff is not None else len(values)))
    dispersion = float(np.std(per_observation, ddof=1)) if len(values) > 1 else 0.0
    if trials == 1.0:
        expected_max = 0.0
    else:
        gamma = 0.5772156649015329
        z = ((1.0 - gamma) * norm.ppf(1.0 - 1.0 / trials)
             + gamma * norm.ppf(1.0 - 1.0 / (trials * math.e)))
        expected_max = dispersion * z
    if selected_returns is not None:
        skewness, kurtosis_value = _return_moments(np.asarray(selected_returns, dtype=float))
    else:
        skewness, kurtosis_value = 0.0, 3.0
    probability = _psr_from_period_sharpe(float(sharpe) / scale, observations,
                                          expected_max, skewness, kurtosis_value)
    return {"dsr_probability": probability, "N_eff": trials,
            "sharpe_dispersion_per_observation": dispersion,
            "expected_max_sharpe": expected_max * scale,
            "selected_skewness": skewness,
            "selected_pearson_kurtosis": kurtosis_value,
            "method": "selection_adjusted_sharpe_probability_v1"}


def cscv_pbo(trial_returns: Sequence[Sequence[float]] | np.ndarray, *, n_splits: int = 6,
             periods_per_year: int = 252) -> dict[str, Any]:
    values = _matrix(trial_returns)
    if n_splits < 2 or n_splits % 2 or values.shape[1] < n_splits:
        raise ValueError("n_splits must be even and no greater than observations")
    trimmed_count = values.shape[1] % n_splits
    trimmed = values[:, trimmed_count:] if trimmed_count else values
    block_size = trimmed.shape[1] // n_splits
    blocks = [np.arange(i * block_size, (i + 1) * block_size) for i in range(n_splits)]
    logits, selected = [], []
    for train_blocks in itertools.combinations(range(n_splits), n_splits // 2):
        train = np.concatenate([blocks[i] for i in train_blocks])
        test = np.concatenate([blocks[i] for i in range(n_splits) if i not in train_blocks])
        train_scores = trial_sharpes(trimmed[:, train], periods_per_year)
        test_scores = trial_sharpes(trimmed[:, test], periods_per_year)
        winner = int(np.argmax(train_scores))
        percentile = (np.sum(test_scores < test_scores[winner]) + .5 * np.sum(test_scores == test_scores[winner])) / len(test_scores)
        percentile = float(np.clip(percentile, 1e-12, 1.0 - 1e-12))
        logits.append(float(math.log(percentile / (1.0 - percentile))))
        selected.append(winner)
    return {"N": int(values.shape[0]), "splits": len(logits), "pbo": float(np.mean(np.asarray(logits) < 0.0)),
            "logit_mean": float(np.mean(logits)), "logits": logits, "selected_trial_indices": selected,
            "trimmed_observations": int(trimmed_count), "block_size": int(block_size),
            "trim_rule": "oldest_non_divisible_observations_removed_before_equal_blocks"}


def _metrics(returns: np.ndarray, periods_per_year: int) -> dict[str, float]:
    wealth = np.cumprod(1.0 + returns)
    peaks = np.maximum.accumulate(wealth)
    drawdowns = wealth / peaks - 1.0
    std = float(returns.std(ddof=1)) if len(returns) > 1 else 0.0
    return {"cagr": float(wealth[-1] ** (periods_per_year / len(returns)) - 1.0), "mdd": float(drawdowns.min()),
            "sharpe": float(returns.mean() / std * math.sqrt(periods_per_year)) if std else 0.0}


def _hac_se(values: np.ndarray, block_length: int) -> float:
    """Newey-West/HAC standard error for a mean, with fixed lag bandwidth."""
    centered = np.asarray(values, dtype=float) - float(np.mean(values))
    lag_max = min(len(centered) - 1, max(1, int(block_length) - 1))
    long_run_variance = float(np.mean(centered ** 2))
    for lag in range(1, lag_max + 1):
        weight = 1.0 - lag / (lag_max + 1.0)
        long_run_variance += 2.0 * weight * float(np.mean(centered[:-lag] * centered[lag:]))
    return math.sqrt(max(long_run_variance, np.finfo(float).eps) / len(centered))


def _sharpe_hac_se(values: np.ndarray, block_length: int, periods_per_year: int) -> float:
    """Lo(2002)-style HAC delta-method SE for an annualized Sharpe ratio."""
    values = np.asarray(values, dtype=float)
    mean = float(np.mean(values))
    sd = float(np.std(values, ddof=1))
    if sd <= np.finfo(float).eps:
        return 0.0
    centered = values - mean
    influence = centered / sd - (mean / (2.0 * sd ** 3)) * (centered ** 2 - sd ** 2)
    return _hac_se(influence, block_length) * math.sqrt(periods_per_year)


def bootstrap_ci(returns: Sequence[float] | np.ndarray, *, metric: str, n_bootstrap: int = 2000,
                 block_length: int = 20, confidence: float = 0.95, seed: int = 20261115,
                 periods_per_year: int = 252) -> dict[str, float | int | str]:
    values = np.asarray(returns, dtype=float)
    if values.ndim != 1 or len(values) < 2 or not np.isfinite(values).all():
        raise ValueError("returns must be a finite vector with at least two observations")
    if metric not in {"cagr", "mdd", "sharpe", "mean"} or n_bootstrap < 100 or block_length < 1 or not 0 < confidence < 1:
        raise ValueError("invalid bootstrap configuration")
    rng = np.random.default_rng(seed)
    restart = min(1.0, max(1.0 / len(values), 1.0 / block_length))
    samples = np.empty(n_bootstrap)
    sample_se = np.empty(n_bootstrap) if metric == "mean" else None
    for b in range(n_bootstrap):
        indices = np.empty(len(values), dtype=int)
        indices[0] = rng.integers(len(values))
        for i in range(1, len(values)):
            indices[i] = rng.integers(len(values)) if rng.random() < restart else (indices[i - 1] + 1) % len(values)
        sample = values[indices]
        samples[b] = float(np.mean(sample)) if metric == "mean" else _metrics(sample, periods_per_year)[metric]
        if sample_se is not None:
            sample_se[b] = _hac_se(sample, block_length)
    alpha = (1.0 - confidence) / 2.0
    observed = float(np.mean(values)) if metric == "mean" else _metrics(values, periods_per_year)[metric]
    if metric == "mean":
        # Studentized block bootstrap: HAC standard error keeps serial dependence
        # in the known-mean/coverage contract instead of treating AR observations
        # as iid.  CAGR/MDD/Sharpe remain direct percentile block CIs.
        se = _hac_se(values, block_length)
        t_values = (samples - observed) / np.maximum(sample_se, np.finfo(float).eps)
        q_low, q_high = np.quantile(t_values, [1.0 - alpha, alpha])
        lower, upper = observed - q_low * se, observed - q_high * se
        method = "circular_stationary_bootstrap_studentized_hac"
    elif metric == "sharpe":
        se = _sharpe_hac_se(values, block_length, periods_per_year)
        z = float(norm.ppf(1.0 - alpha))
        lower, upper = observed - z * se, observed + z * se
        method = "lo2002_hac_delta_normal"
    else:
        lower, upper = np.quantile(samples, [alpha, 1.0 - alpha])
        method = "circular_stationary_bootstrap_percentile"
    return {"metric": metric, "observed": observed, "lower": float(lower), "upper": float(upper), "confidence": confidence,
            "n_bootstrap": n_bootstrap, "block_length": block_length, "seed": seed,
            "method": method}


def period_bootstrap_cis(period_paths: Mapping[str, Sequence[float]], *, config: Mapping[str, Any]) -> dict[str, Any]:
    """Bootstrap each named period independently; never average paths by index."""
    bootstrap = config["bootstrap"]
    return {name: {metric: bootstrap_ci(path, metric=metric, **bootstrap) for metric in ("cagr", "mdd", "sharpe")}
            for name, path in sorted(period_paths.items())}


def fixed_walk_forward_windows(config: Mapping[str, Any] | None = None) -> list[dict[str, str]]:
    return [dict(window) for window in _locked_config(config)["walk_forward"]]


def _trial_rows(trials: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    rows = list(trials)
    if not rows or any("returns" not in row for row in rows):
        raise ValueError("every search trial must contain returns")
    return rows


def _registry_status(rows: Sequence[Mapping[str, Any]], cfg: Mapping[str, Any]) -> dict[str, Any]:
    expected = cfg["expected_search"]
    keys = [(row.get("strategy"), row.get("period")) for row in rows]
    valid = [key for key in keys if None not in key]
    duplicate = sorted({key for key in valid if valid.count(key) > 1}, key=str)
    strategies, periods = {key[0] for key in valid}, {key[1] for key in valid}
    complete = (len(rows) == int(expected["total_trials"]) and len(valid) == len(rows)
                and len(strategies) == int(expected["strategies"]) and len(periods) == int(expected["periods"]) and not duplicate)
    identity_errors, registration_errors = [], []
    for index, row in enumerate(rows):
        try:
            candidate_identity(row)
        except ValueError as exc:
            identity_errors.append({"row": index, "error": str(exc)})
        else:
            expected_family = registered_family_id(candidate_identity(row), strategy=row.get("strategy"))
            supplied_family = row.get("family_id")
            if supplied_family not in (None, "") and str(supplied_family) != expected_family:
                identity_errors.append({"row": index, "error": "family_id is not registered"})
        if row.get("registration_artifact_sha256") != REGISTRATION_ARTIFACT_SHA256:
            registration_errors.append(index)
    expected_strategies = set(_family_registry().get("strategies", {}))
    unknown_strategies = sorted(set(str(key[0]) for key in valid) - expected_strategies)
    if unknown_strategies:
        raise ValueError("strategy is not registered: " + ",".join(unknown_strategies))
    return {"complete": complete and not identity_errors and not registration_errors, "expected_trials": int(expected["total_trials"]),
            "observed_trials": len(rows), "strategies": len(strategies), "periods": len(periods),
            "duplicate_keys": [list(key) for key in duplicate], "missing_identity_rows": identity_errors,
            "registration_errors": registration_errors, "unknown_strategies": unknown_strategies,
            "family_registry_sha256": FAMILY_REGISTRY_SHA256}


def _oos_status(rows: Sequence[Mapping[str, Any]], windows: Sequence[Mapping[str, str]], min_observations: int,
                strategy_key: str) -> dict[str, dict[str, Any]]:
    names = [str(window["name"]) for window in windows]
    output = {}
    for strategy in sorted({str(row.get(strategy_key, "")) for row in rows}):
        group = [row for row in rows if str(row.get(strategy_key, "")) == strategy]
        unique_arrays: dict[str, dict[str, Any]] = {}
        run_digests: dict[tuple[str, str], str] = {}
        malformed = False
        for row in group:
            supplied, run_id = row.get("oos_returns", row.get("oos")), row.get("oos_run_id", row.get("run_id"))
            if not isinstance(supplied, Mapping) or not run_id:
                malformed = True
                continue
            for name in names:
                array = np.asarray(supplied.get(name), dtype=float) if supplied.get(name) is not None else np.asarray([])
                if array.ndim != 1 or not len(array) or not np.isfinite(array).all():
                    malformed = True
                    continue
                digest = hashlib.sha256(array.tobytes()).hexdigest()
                key = (name, str(run_id))
                if key in run_digests and run_digests[key] != digest:
                    malformed = True
                run_digests[key] = digest
                # One fixed path per named OOS window. Identical paths emitted
                # by the six period rows are one path; distinct paths conflict.
                previous = unique_arrays.setdefault(name, {"digest": digest, "array": array})
                if previous["digest"] != digest:
                    malformed = True
        counts = {name: (len(unique_arrays[name]["array"]) if name in unique_arrays else 0) for name in names}
        output[strategy] = {"windows": len(names), "required_windows": len(names), "observations": counts,
                            "deduplicated_paths": len(unique_arrays),
                            "path_conflicts": malformed,
                            "complete": not malformed and len(unique_arrays) == len(names) and all(count >= min_observations for count in counts.values())}
    return output


def _oos_paths(rows: Sequence[Mapping[str, Any]], windows: Sequence[Mapping[str, str]], strategy: str,
               strategy_key: str) -> dict[str, np.ndarray]:
    paths: dict[str, np.ndarray] = {}
    for row in rows:
        if str(row.get(strategy_key, "")) != strategy:
            continue
        supplied = row.get("oos_returns", row.get("oos"))
        if not isinstance(supplied, Mapping):
            continue
        for window in windows:
            name = str(window["name"])
            if supplied.get(name) is None:
                continue
            array = np.asarray(supplied[name], dtype=float)
            if array.ndim == 1 and len(array) and np.isfinite(array).all():
                if name not in paths:
                    paths[name] = array
                elif not np.array_equal(paths[name], array):
                    return {}
    return paths


def evaluate_search(trials: Iterable[Mapping[str, Any]], run_set_id: str, *, config: Mapping[str, Any] | None = None,
                    strategy_key: str = "strategy") -> dict[str, Any]:
    enforce(run_set_id)
    cfg, rows = _locked_config(config), _trial_rows(trials)
    registry = _registry_status(rows, cfg)
    matrix, ppy = _matrix([row["returns"] for row in rows]), int(cfg["periods_per_year"])
    annual_sharpes = trial_sharpes(matrix, ppy)
    winner_index = int(np.argmax(annual_sharpes))
    moments = _return_moments(matrix[winner_index])
    identity = identity_n_eff(rows, int(cfg["expected_search"]["total_trials"])) if registry["complete"] else {
        "raw_evaluations": len(rows), "unique_candidates": None, "clusters": None, "N_eff": None,
        "formula_version": N_EFF_FORMULA_VERSION, "formula": "not computed until registry is complete",
        "identity_fields": list(IDENTITY_FIELDS), "trial_budget": int(cfg["expected_search"]["total_trials"])}
    dsr = deflated_sharpe_ratio(annual_sharpes, matrix.shape[1], n_eff=identity["N_eff"] if identity["N_eff"] is not None else len(rows),
                                periods_per_year=ppy, selected_returns=matrix[winner_index])
    pbo = cscv_pbo(matrix, n_splits=int(cfg["cscv_splits"]), periods_per_year=ppy)
    psr = probabilistic_sharpe_ratio(float(np.max(annual_sharpes)), matrix.shape[1], skewness=moments[0],
                                     kurtosis_value=moments[1], periods_per_year=ppy)
    windows, oos, thresholds = fixed_walk_forward_windows(cfg), _oos_status(rows, fixed_walk_forward_windows(cfg), int(cfg["thresholds"]["min_oos_observations"]), strategy_key), cfg["thresholds"]
    out = {"run_set_id": run_set_id, "config_version": cfg["config_version"], "config_fingerprint": CONFIG_FINGERPRINT,
           "registration_artifact_sha256": REGISTRATION_ARTIFACT_SHA256,
           "search": {"N": len(rows), "N_eff": identity["N_eff"], "registry": registry, "n_eff_provenance": identity,
                       "moments": {"skewness": moments[0], "kurtosis": moments[1]}, "DSR": dsr, "PBO": pbo,
                       "PSR": psr},
           "walk_forward": windows, "strategies": {}}
    for strategy, grouped in itertools.groupby(sorted(rows, key=lambda row: str(row.get(strategy_key, ""))), key=lambda row: str(row.get(strategy_key, ""))):
        group = list(grouped)
        oos_paths = _oos_paths(rows, windows, strategy, strategy_key)
        cis = period_bootstrap_cis(oos_paths, config=cfg)
        complete_cis = len(oos_paths) == len(windows)
        group_matrix = _matrix([row["returns"] for row in group])
        group_sharpes = trial_sharpes(group_matrix, ppy)
        try:
            group_identity = identity_n_eff(group, len(group))
            strategy_n_eff = float(group_identity["N_eff"])
        except ValueError:
            group_identity = {"N_eff": None, "formula_version": N_EFF_FORMULA_VERSION, "trial_budget": len(group)}
            strategy_n_eff = None
        group_winner = int(np.argmax(group_sharpes))
        group_moments = _return_moments(group_matrix[group_winner])
        strategy_dsr = deflated_sharpe_ratio(
            group_sharpes, group_matrix.shape[1], n_eff=strategy_n_eff if strategy_n_eff is not None else len(group),
            benchmark_sharpe=float(cfg.get("benchmark_sharpe", 0.0)), periods_per_year=ppy,
            selected_returns=group_matrix[group_winner],
        )
        strategy_psr = probabilistic_sharpe_ratio(
            float(group_sharpes[group_winner]), group_matrix.shape[1],
            benchmark_sharpe=float(cfg.get("benchmark_sharpe", 0.0)),
            skewness=group_moments[0], kurtosis_value=group_moments[1], periods_per_year=ppy,
        )
        strategy_pbo = cscv_pbo(group_matrix, n_splits=int(cfg["cscv_splits"]), periods_per_year=ppy)
        enough = (registry["complete"] and len(group) >= int(thresholds["min_trials_per_strategy"]) and len(group[0]["returns"]) >= int(thresholds["min_observations"])
                  and oos.get(strategy, {}).get("complete", False) and oos.get(strategy, {}).get("windows", 0) >= int(thresholds["min_oos_periods"]) and complete_cis)
        ci_pass = bool(cis) and all(cis[p]["cagr"]["lower"] >= thresholds["min_cagr_ci_lower"] and cis[p]["sharpe"]["lower"] >= thresholds["min_sharpe_ci_lower"] and cis[p]["mdd"]["lower"] >= thresholds["min_mdd_ci_lower"] for p in cis)
        passed = (enough and strategy_psr >= thresholds["min_psr_probability"]
                  and strategy_dsr["dsr_probability"] >= thresholds["min_dsr_probability"]
                  and strategy_pbo["pbo"] <= thresholds["max_pbo"] and ci_pass)
        out["strategies"][strategy] = {"trial_count": len(group), "N_eff": strategy_n_eff, "oos": oos.get(strategy, {}),
                                        "n_eff_provenance": group_identity, "PSR": strategy_psr,
                                        "DSR": strategy_dsr, "PBO": strategy_pbo,
                                        "bootstrap": {"aggregation": "independent_period_paths", "periods": cis},
                                        "verdict": "pass" if passed else ("fail" if enough else "insufficient_data"), "thresholds": dict(thresholds)}
    return out
