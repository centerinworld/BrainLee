import copy
import math

import numpy as np
import pytest
from scipy.stats import norm


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: statistically intensive coverage validation")

from btfix_p0_3 import (
    CONFIG_FINGERPRINT,
    IDENTITY_FIELDS,
    REGISTRATION_ARTIFACT_SHA256,
    bootstrap_ci,
    cscv_pbo,
    count_trials,
    deflated_sharpe_ratio,
    effective_n,
    enforce,
    evaluate_search,
    fixed_walk_forward_windows,
    identity_n_eff,
    load_config,
    period_bootstrap_cis,
    registered_family_id,
)


def _row(strategy, period, i, returns=None, oos=None):
    return {
        "strategy": strategy,
        "period": period,
        "run_id": f"run-{i}",
        "returns": np.asarray(returns if returns is not None else np.linspace(-.001, .002, 80)),
        "oos_returns": oos or {f"wf_0{j}": np.full(20, .001) for j in range(1, 5)},
        "registration_artifact_sha256": REGISTRATION_ARTIFACT_SHA256,
        **{field: f"{field}-0" for field in IDENTITY_FIELDS},
    }


def test_only_rebase_run_sets_are_eligible():
    enforce("rs_20261115_rebase")
    with pytest.raises(ValueError, match="run_set_id"):
        enforce("legacy")


def test_identity_n_eff_records_formula_and_budget():
    rows = [_row("composite", "p", i) for i in range(6)]
    rows[1] = dict(rows[0], run_id="run-1")
    family = registered_family_id(tuple(rows[0][field] for field in IDENTITY_FIELDS), strategy="composite")
    rows[2] = dict(rows[0], run_id="run-2", family_id=family)
    rows[3] = dict(rows[0], run_id="run-3", family_id=family)
    result = identity_n_eff(rows, trial_budget=162)
    assert result["raw_evaluations"] == 6
    assert result["unique_candidates"] == 1
    assert result["clusters"] == 1
    assert result["N_eff"] == 1
    assert result["formula_version"] == "identity-family-v1"
    assert result["trial_budget"] == 162
    assert "correlation_rule" in result


def test_identity_family_registry_collapses_preregistered_correlated_variants():
    rows = [_row("composite", "p", i) for i in range(3)]
    family_key = ("composite", "default")
    family = registered_family_id(tuple(rows[0][field] for field in IDENTITY_FIELDS), family_key, strategy="composite")
    for i, row in enumerate(rows):
        row["parameter_hash"] = f"parameter-{i}"
        row["family_key"] = family_key
        row["family_id"] = family
    result = identity_n_eff(rows, trial_budget=3)
    assert result["unique_candidates"] == 3
    assert result["clusters"] == 1
    assert result["N_eff"] == 1


def test_array_count_keeps_perfect_correlation_finite():
    x = np.arange(100, dtype=float) / 10000
    assert count_trials(np.vstack([x, x, x]))["N"] == 3
    assert effective_n(np.vstack([x, x, x])) == pytest.approx(1.0)


def test_dsr_is_independent_hand_computation_with_T_skew_and_kurtosis():
    annual = np.array([.4, .7, .9, 1.1, 1.2])
    T, ppy, skewness, pearson_kurtosis = 60, 252, .8, 5.0
    per = annual / math.sqrt(ppy)
    dispersion = np.std(per, ddof=1)
    gamma = 0.5772156649015329
    z = ((1 - gamma) * norm.ppf(1 - 1 / 5)
         + gamma * norm.ppf(1 - 1 / (5 * math.e)))
    sr_star = dispersion * z
    denominator = math.sqrt((1 - skewness * per.max() + ((pearson_kurtosis - 1) / 4) * per.max() ** 2) / (T - 1))
    expected = norm.cdf((per.max() - sr_star) / denominator)
    result = deflated_sharpe_ratio(annual, T, skewness=skewness, kurtosis_value=pearson_kurtosis, periods_per_year=ppy)
    assert result["dsr_probability"] == pytest.approx(expected, rel=1e-12)
    assert result["method"] == "bailey_lopez_de_prado_dsr_psr_sr_star"


def test_dsr_n_eff_one_has_zero_selection_uplift():
    result = deflated_sharpe_ratio([1.0, 1.0], 252, n_eff=1, periods_per_year=252)
    assert result["expected_max_sharpe"] == 0.0
    assert math.isfinite(result["dsr_probability"])


def test_cscv_trims_oldest_observations_to_equal_blocks():
    result = cscv_pbo(np.arange(3 * 10, dtype=float).reshape(3, 10) / 10000, n_splits=6, periods_per_year=1)
    assert result["trimmed_observations"] == 4
    assert result["block_size"] == 1
    assert result["trim_rule"].startswith("oldest_")


def test_dsr_honors_nonzero_benchmark():
    zero = deflated_sharpe_ratio([0.4, 0.5, 0.6], 252, n_eff=3, periods_per_year=252)
    benchmarked = deflated_sharpe_ratio([0.4, 0.5, 0.6], 252, n_eff=3, benchmark_sharpe=0.4, periods_per_year=252)
    assert benchmarked["benchmark_sharpe"] == 0.4
    assert benchmarked["expected_max_sharpe"] > zero["expected_max_sharpe"]
    assert benchmarked["dsr_probability"] < zero["dsr_probability"]


def test_dsr_uses_selected_trial_moments_not_pooled_moments():
    sharpes = np.array([0.4, 0.9])
    selected = np.linspace(-.02, .03, 60)
    result = deflated_sharpe_ratio(sharpes, 60, n_eff=2, periods_per_year=252, selected_returns=selected)
    from scipy.stats import kurtosis as scipy_kurtosis, skew as scipy_skew
    assert result["selected_skewness"] == pytest.approx(float(scipy_skew(selected, bias=False)))
    assert result["selected_pearson_kurtosis"] == pytest.approx(float(scipy_kurtosis(selected, fisher=False, bias=False)))


def test_bootstrap_is_reproducible_and_mean_ci_covers_known_mean():
    rng = np.random.default_rng(31)
    returns = rng.normal(.001, .01, 2000)
    first = bootstrap_ci(returns, metric="sharpe", n_bootstrap=300, block_length=10)
    second = bootstrap_ci(returns, metric="sharpe", n_bootstrap=300, block_length=10)
    assert first == second
    mean_ci = bootstrap_ci(returns, metric="mean", n_bootstrap=500, block_length=10)
    assert mean_ci["lower"] <= .001 <= mean_ci["upper"]


def test_studentized_bootstrap_uses_replicate_specific_hac_standard_errors():
    returns = np.sin(np.linspace(0, 30, 300)) * 0.01 + 0.001
    result = bootstrap_ci(returns, metric="mean", n_bootstrap=300, block_length=10)
    assert result["method"] == "circular_stationary_bootstrap_studentized_hac"
    assert result["lower"] < result["upper"]


def test_period_bootstrap_does_not_make_a_positional_average_path():
    config = load_config()
    paths = {"p1": np.full(80, .001), "p2": np.full(80, -.001)}
    result = period_bootstrap_cis(paths, config=config)
    assert set(result) == {"p1", "p2"}
    assert result["p1"]["cagr"]["observed"] > 0
    assert result["p2"]["cagr"]["observed"] < 0


def test_config_and_immutable_registration_are_verified():
    config = load_config()
    assert config["config_fingerprint"] == CONFIG_FINGERPRINT
    assert fixed_walk_forward_windows(config)[0]["train_start"] == "2020-03-01"
    tampered = copy.deepcopy(config)
    tampered["thresholds"]["max_pbo"] = 1.0
    with pytest.raises(ValueError, match="config"):
        fixed_walk_forward_windows(tampered)


def test_oos_paths_are_deduplicated_by_run_id_and_array_hash():
    config = load_config()
    rows = []
    strategies = ["composite", "contract_momentum", "deep_recovery", "earnings_conviction", "earnings_supply_discovery", "extreme_dd_volume", "golden_cross", "high_profit_compound", "low_base_breakout", "megatrend", "minervini", "moonshot_turnaround", "recovery", "regime_adaptive", "se_momentum", "sector_focus", "turnaround", "v_trend", "v1_value", "v10", "v11", "v12", "v2", "v4", "v5", "v8", "vbr"]
    for i in range(162):
        rows.append(_row(strategies[i // 6], f"p{i % 6}", i))
    # Six rows for one strategy repeat the same registered OOS arrays; counts stay 20.
    result = evaluate_search(rows, "rs_20261115_rebase_test")
    assert result["search"]["registry"]["complete"] is True
    assert result["strategies"]["composite"]["oos"]["observations"]["wf_01"] == 20
    assert result["strategies"]["composite"]["oos"]["deduplicated_paths"] == 4


def test_incomplete_registration_is_insufficient_data():
    rows = [_row("composite", "p0", 0)]
    rows[0] = dict(rows[0], registration_artifact_sha256="wrong")
    result = evaluate_search(rows, "rs_20261115_rebase_bad")
    assert result["search"]["registry"]["complete"] is False
    assert result["strategies"]["composite"]["verdict"] == "insufficient_data"


def test_unregistered_family_label_is_rejected():
    rows = [_row("composite", "p", 0), _row("composite", "q", 1)]
    rows[0]["family_id"] = "arbitrary-family"
    with pytest.raises(ValueError, match="family_id"):
        identity_n_eff(rows, trial_budget=2)


def test_oos_conflicting_paths_for_one_fixed_window_are_not_summed():
    rows = [_row("composite", f"p{i}", i) for i in range(6)]
    rows[0]["oos_returns"]["wf_01"] = np.full(20, .001)
    rows[1]["oos_returns"]["wf_01"] = np.full(20, .002)
    result = evaluate_search(rows, "rs_20261115_rebase_conflict")
    oos = result["strategies"]["composite"]["oos"]
    assert oos["observations"]["wf_01"] == 20
    assert oos["path_conflicts"] is True
    assert oos["complete"] is False


def test_strategy_verdict_uses_strategy_specific_selection_statistics():
    rows = []
    strategies = ["composite", "contract_momentum", "deep_recovery", "earnings_conviction", "earnings_supply_discovery", "extreme_dd_volume", "golden_cross", "high_profit_compound", "low_base_breakout", "megatrend", "minervini", "moonshot_turnaround", "recovery", "regime_adaptive", "se_momentum", "sector_focus", "turnaround", "v_trend", "v1_value", "v10", "v11", "v12", "v2", "v4", "v5", "v8", "vbr"]
    for i in range(162):
        strategy = "composite" if i < 6 else strategies[i // 6]
        row = _row(strategy, f"p{i % 6}", i, returns=np.full(80, 0.0001 if strategy == "s0" else 0.002))
        row["parameter_hash"] = f"parameter-{i}"
        rows.append(row)
    result = evaluate_search(rows, "rs_20261115_rebase_strategy_specific")
    assert result["strategies"]["composite"]["DSR"]["N"] == 6
    assert result["strategies"]["composite"]["PBO"]["N"] == 6
    assert result["search"]["DSR"]["N"] == 162
    assert result["strategies"]["composite"]["DSR"]["N_eff"] != result["search"]["DSR"]["N_eff"]


def test_unknown_strategy_is_a_hard_registry_error():
    with pytest.raises(ValueError, match="not registered"):
        identity_n_eff([_row("not_registered", "p", 0)], trial_budget=1)


@pytest.mark.slow
def test_hac_sharpe_ci_ar1_coverage_is_nominal():
    rng = np.random.default_rng(20261116)
    phi, mu, innovation_sd = 0.6, 0.001, 0.01
    n, reps = 500, 200
    stationary_sd = innovation_sd / math.sqrt(1 - phi ** 2)
    true_sharpe = mu / stationary_sd * math.sqrt(252)
    covered = 0
    for _ in range(reps):
        x = np.empty(n)
        x[0] = mu + rng.normal(0, stationary_sd)
        innovations = rng.normal(0, innovation_sd, n - 1)
        for i in range(1, n):
            x[i] = mu + phi * (x[i - 1] - mu) + innovations[i - 1]
        ci = bootstrap_ci(x, metric="sharpe", n_bootstrap=200, block_length=40, seed=int(rng.integers(2**32 - 1)))
        covered += ci["lower"] <= true_sharpe <= ci["upper"]
    assert 0.90 <= covered / reps <= 0.99
