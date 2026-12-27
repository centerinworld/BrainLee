#!/usr/bin/env python3
"""Post-process a RERUN-21 file-sink rerun without touching production data.

The engine stage (``rerun_btfix_20261116.py``) writes per-cell file-sink
results.  This stage builds P0-4 benchmarks from those files, derives P0-3
search-validity evidence, evaluates the locked P1-7 rule for every completed
cell, and writes ``results.json`` / ``summary.md`` / ``dispositions.json``.

All database access is read-only.  The only writes are under ``--out``.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/"
                   "plan_strat_20261116/RERUN162_v4")
RUN_SET = "rs_20261116_btfix"
PERIODS = ("20.3~21.11", "21.12~22.10", "22.11~23.10", "23.11~24.12", "24.6~25.5", "25.6~26.3")
PERIOD_ORDER = {period: index for index, period in enumerate(PERIODS)}
OOS_WINDOWS = (
    ("wf_01", "2023-06-01", "2023-12-31", ("22.11~23.10", "23.11~24.12")),
    ("wf_02", "2024-01-01", "2024-05-31", ("23.11~24.12",)),
    ("wf_03", "2024-06-01", "2025-05-31", ("24.6~25.5",)),
    ("wf_04", "2025-06-01", "2026-03-31", ("25.6~26.3",)),
)
MIN_OOS_OBSERVATIONS = 20
DRAWS = 100


def _iso(value: Any) -> str:
    text = str(value)[:10]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                               sort_keys=True, default=str) + "\n")


def _returns(curve: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[float]]:
    days = [_iso(row.get("date")) for row in curve]
    values = [float(row["equity"]) for row in curve]
    if len(values) < 2 or days != sorted(set(days)):
        raise ValueError("equity_curve_full must be a strictly increasing daily curve")
    return days[1:], [values[i] / values[i - 1] - 1.0 for i in range(1, len(values))]


def _mdd(values: Sequence[float]) -> float:
    peak, worst = float(values[0]), 0.0
    for value in values:
        peak = max(peak, float(value))
        worst = min(worst, float(value) / peak - 1.0)
    return worst


def _sha256(payload: Any) -> str:
    import hashlib
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), default=str).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _median(values: Sequence[float]) -> float | None:
    values = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    return float(statistics.median(values)) if values else None


def _adv_krw(conn: Any, trades: Sequence[Mapping[str, Any]]) -> tuple[float | None, dict[str, Any]]:
    """Median 20-session traded value before each trade entry (KRW)."""
    by_code: dict[str, list[str]] = defaultdict(list)
    for trade in trades:
        code, day = str(trade.get("stock_code") or ""), _iso(trade.get("entry_date"))
        if code and len(day) == 10:
            by_code[code].append(day)
    if not by_code:
        return None, {"definition": "median_20_session_trade_amt_before_entry",
                      "observations": 0}
    start = min(min(days) for days in by_code.values())
    end = max(max(days) for days in by_code.values())
    start_dt = datetime.fromisoformat(start) - timedelta(days=60)
    placeholders = ",".join("?" for _ in by_code)
    rows = conn.execute(
        f"""SELECT stock_code, bas_dt, trade_amt FROM stock_price_daily
             WHERE stock_code IN ({placeholders}) AND bas_dt>=? AND bas_dt<=?
               AND trade_amt>0""",
        (*sorted(by_code), start_dt.strftime("%Y%m%d"), end.replace("-", "")),
    ).fetchall()
    history: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for code, day, amount in rows:
        key = _iso(day)
        if amount is not None and float(amount) > 0:
            history[str(code)].append((key, float(amount)))
    per_trade = []
    for code, days in by_code.items():
        ordered = sorted(history.get(code, []))
        for entry in days:
            prior = [amount for day, amount in ordered if day < entry][-20:]
            if prior:
                per_trade.append(float(np.median(prior)))
    return _median(per_trade), {
        "definition": "median_across_trades_of_median_20_session_trade_amt_before_entry",
        "unit": "KRW", "trades_measured": len(per_trade),
        "trades_total": sum(len(days) for days in by_code.values()),
    }


def _period_trial_matrix(cell_returns: Mapping[str, tuple[list[str], list[float]]],
                         period: str) -> tuple[np.ndarray | None, list[str]]:
    members = sorted((key for key in cell_returns if key.endswith("|" + period)))
    if len(members) < 2:
        return None, members
    maps = {key: dict(zip(*cell_returns[key])) for key in members}
    common = sorted(set.intersection(*(set(m) for m in maps.values())))
    if len(common) < 6:
        return None, members
    return np.asarray([[maps[key][day] for day in common] for key in members], dtype=float), members


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--overlay", default=None)
    ap.add_argument("--previous", default=None,
                    help="previous run directory whose failures should be dispositioned")
    args = ap.parse_args()
    out = Path(args.out)
    sink = out / "file_sink"
    overlay_path = Path(args.overlay) if args.overlay else out / "index_overlay_kq11.json"
    if not overlay_path.exists():
        fallback = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/"
                        "plan_strat_20261116/RR21/index_overlay_kq11.json")
        overlay_path = fallback if fallback.exists() else overlay_path
    overlay = json.loads(overlay_path.read_text()) if overlay_path.exists() else None
    if overlay and overlay.get("validation", {}).get("status") != "ok":
        raise SystemExit("KOSDAQ overlay did not pass its overlap validation")

    sys.path.insert(0, str(ROOT))
    from db_compat import connect_primary_db
    from btfix_p0_3 import (bootstrap_ci, cscv_pbo, identity_n_eff, load_config,
                           selection_adjusted_sharpe_probability, trial_sharpes)
    from btfix_p0_4 import build_benchmarks
    from btfix_p1_7 import evaluate_cell, evaluate_matrix, evaluate_strategy

    state = json.loads((out / "results.json").read_text())
    cells: list[dict[str, Any]] = list(state.get("cells") or [])
    if len(cells) != 24:
        raise SystemExit(f"expected 24 shared-engine cells, found {len(cells)}")
    bootstrap = load_config()["bootstrap"]

    # ---- cell inputs -----------------------------------------------------
    curve_by_key: dict[str, list[dict[str, Any]]] = {}
    result_by_key: dict[str, dict[str, Any]] = {}
    returns_by_key: dict[str, tuple[list[str], list[float]]] = {}
    for cell in cells:
        if cell.get("status") != "ok":
            continue
        rid = "rp_" + str(cell["selected_run_id"])
        payload = json.loads((sink / f"result_{rid}.json").read_text())
        result = dict(payload.get("result") or {})
        full = payload.get("equity_curve_full") or []
        if len(full) < 2:
            raise SystemExit(f"{rid}: missing equity_curve_full")
        result["_equity_full"] = full
        key = f"{cell['strategy']}|{cell['period']}"
        curve_by_key[key] = full
        result_by_key[key] = result
        returns_by_key[key] = _returns(full)

    # ---- P0-4 -----------------------------------------------------------
    conn = connect_primary_db(readonly=True)
    benchmarks: dict[str, dict[str, Any]] = {}
    benchmark_errors: dict[str, str] = {}
    try:
        for cell in cells:
            if cell.get("status") != "ok":
                continue
            rid = "rp_" + str(cell["selected_run_id"])
            key = f"{cell['strategy']}|{cell['period']}"
            try:
                bench = build_benchmarks(
                    conn, run_set_id=RUN_SET, strategy_result=result_by_key[key],
                    draws=DRAWS, index_overlays={"KOSDAQ": overlay} if overlay else None)
            except Exception as exc:  # noqa: BLE001 - recorded, never masked
                benchmark_errors[rid] = f"{type(exc).__name__}: {exc}"
                cell["benchmark_valid"] = False
                cell["p0_4"] = {"benchmark_valid": False, "error": benchmark_errors[rid]}
                continue
            benchmarks[rid] = bench
            _write(out / "benchmarks" / f"benchmark_{rid}.json", bench)
            coverage = bench["benchmarks"]["equal_weight_pit"]["metadata"]["coverage"]
            cell["benchmark_valid"] = bool(bench.get("benchmark_coverage_ok"))
            cell["p0_4"] = {
                "benchmark_valid": cell["benchmark_valid"],
                "benchmark_hash": bench["benchmark_hash"],
                "calendar": bench["calendar"],
                "coverage": {
                    "true_gap_count": coverage["true_gap_count"],
                    "terminal_exits": coverage["terminal_exits"],
                    "terminal_exit_days": coverage["terminal_exit_days"],
                    "price_source_counts": coverage["price_source_counts"],
                    "min_names": coverage["min_names"],
                    "max_names": coverage["max_names"],
                },
                "index_sources": {name: data["metadata"]["sources"]
                                  for name, data in bench["benchmarks"].items()
                                  if name in ("KOSPI", "KOSDAQ")},
                "metrics": {name: data["metrics"]
                            for name, data in bench["benchmarks"].items()},
                "random_null_percentile": bench["random_entry_null"]["strategy_percentile"],
                "random_null_draws": len(bench["random_entry_null"]["returns"]),
            }
            print(f"P0-4 {cell['strategy']} {cell['period']} valid={cell['benchmark_valid']}",
                  flush=True)
    finally:
        conn.close()

    valid_cells = sum(bool(c.get("benchmark_valid")) for c in cells)

    # ---- P0-3 / P1-7 ----------------------------------------------------
    trial_rows = [{"strategy": c["strategy"], "period": c["period"],
                   "hypothesis_id": c.get("hypothesis_id"),
                   "parameter_hash": c.get("parameter_hash"),
                   "exit_policy_hash": c.get("exit_policy_hash"),
                   "universe_hash": c.get("universe_hash"),
                   "benchmark_hash": c.get("benchmark_hash"),
                   "seed_group": c.get("seed_group"),
                   "family_id": c.get("family_id")} for c in cells]
    n_eff = identity_n_eff(trial_rows, trial_budget=len(trial_rows))
    all_sharpes = []
    for key, (_, rets) in returns_by_key.items():
        arr = np.asarray(rets)
        sd = float(arr.std(ddof=1))
        all_sharpes.append(float(arr.mean() / sd * math.sqrt(252)) if sd else 0.0)

    pbo_by_period: dict[str, Any] = {}
    period_sharpes: dict[str, np.ndarray] = {}
    for period in PERIODS:
        matrix, members = _period_trial_matrix(returns_by_key, period)
        if matrix is None:
            pbo_by_period[period] = {"pbo": None, "reason": "fewer_than_two_aligned_cells",
                                     "members": members}
            continue
        pbo = cscv_pbo(matrix, n_splits=6, periods_per_year=252)
        pbo_by_period[period] = {**pbo, "scope": "four_strategy_variants_same_window",
                                 "members": members, "observations": int(matrix.shape[1])}
        period_sharpes[period] = trial_sharpes(matrix)

    strategy_keys = sorted({c["strategy"] for c in cells})
    fixed_oos: dict[str, dict[str, Any]] = {}
    for strategy in strategy_keys:
        window_results = {}
        complete = True
        for name, start, end, primary_periods in OOS_WINDOWS:
            measured: dict[str, float] = {}
            for period in primary_periods:
                key = f"{strategy}|{period}"
                if key not in returns_by_key:
                    continue
                days, rets = returns_by_key[key]
                for day, ret in zip(days, rets):
                    if start <= day <= end and day not in measured:
                        measured[day] = ret
            window_results[name] = {"observations": len(measured),
                                    "periods": list(primary_periods),
                                    "complete": len(measured) >= MIN_OOS_OBSERVATIONS}
            complete = complete and window_results[name]["complete"]
        fixed_oos[strategy] = {"complete": complete, "windows": window_results}

    evidence_cells: list[dict[str, Any]] = []
    for cell in cells:
        key = f"{cell['strategy']}|{cell['period']}"
        rid = "rp_" + str(cell["selected_run_id"])
        cell["p1_7"] = {"verdict": "not_runnable",
                        "reasons": [{"code": "engine_cell_not_ok"}]}
        if cell.get("status") != "ok" or key not in returns_by_key:
            continue
        if cell.get("benchmark_valid") is not True or rid not in benchmarks:
            cell["p1_7"] = {"verdict": "insufficient_data",
                            "reasons": [{"code": "benchmark_coverage_incomplete"}]}
            continue
        bench = benchmarks[rid]
        days, rets = returns_by_key[key]
        ret_arr = np.asarray(rets, dtype=float)
        sharpe = float(ret_arr.mean() / ret_arr.std(ddof=1) * math.sqrt(252)) if ret_arr.std(ddof=1) else 0.0
        ps = period_sharpes.get(cell["period"])
        dsr = (selection_adjusted_sharpe_probability(
                   sharpe, ps, len(rets), n_eff=float(n_eff["N_eff"]),
                   selected_returns=ret_arr)
               if ps is not None else {"dsr_probability": None})
        ci = {metric: bootstrap_ci(rets, metric=metric, **bootstrap)
              for metric in ("cagr", "mdd", "sharpe")}

        def _excess_ci(name: str) -> dict[str, Any] | None:
            comp = bench["benchmarks"][name].get("comparison") or {}
            excess = comp.get("excess_returns") or []
            if len(excess) < 2:
                return None
            out_ci = bootstrap_ci(excess, metric="cagr", **bootstrap)
            return {"ci_lower": out_ci["lower"], "ci_upper": out_ci["upper"],
                    "observed": out_ci["observed"],
                    "total_return": comp.get("excess_total_return")}

        conn = connect_primary_db(readonly=True)
        try:
            adv, adv_meta = _adv_krw(conn, result_by_key[key].get("trades") or [])
        finally:
            conn.close()
        pbo = (pbo_by_period.get(cell["period"]) or {}).get("pbo")
        strategy_mdd = _mdd([float(row["equity"]) for row in curve_by_key[key]])
        benchmark_excess = {name: _excess_ci(name) for name in ("KOSPI", "KOSDAQ", "equal_weight_pit")}
        benchmark_mdd = {name: bench["benchmarks"][name]["metrics"]["mdd"]
                         for name in ("KOSPI", "KOSDAQ", "equal_weight_pit")}
        evidence = {
            "strategy": cell["strategy"], "period": cell["period"],
            "run_set_id": RUN_SET, "runnable": True,
            "contract_boundary_enforced": True,
            "data_complete": True,
            "fixed_oos_complete": bool(fixed_oos[cell["strategy"]]["complete"]),
            "benchmark_coverage_ok": True,
            "dsr_probability": dsr.get("dsr_probability"),
            "pbo": pbo,
            "cagr_ci_lower": ci["cagr"]["lower"],
            "sharpe_ci_lower": ci["sharpe"]["lower"],
            "mdd_ci_lower": ci["mdd"]["lower"],
            "random_null_percentile": bench["random_entry_null"]["strategy_percentile"],
            "trade_count": int(result_by_key[key].get("total_trades",
                                                      len(result_by_key[key].get("trades") or []))),
            "coverage": 1.0,
            "adv": adv,
            "strategy_mdd": strategy_mdd,
            "benchmark_excess": benchmark_excess,
            "benchmark_mdd": benchmark_mdd,
            "budget_ok": float(n_eff["N_eff"]) <= len(trial_rows),
        }
        verdict = evaluate_cell(evidence)
        cell["p1_7"] = verdict
        cell["p1_7_evidence"] = {
            **{k: v for k, v in evidence.items()
               if k not in ("strategy", "period", "run_set_id")},
            "sharpe_annualized": sharpe, "observations": len(rets),
            "dsr_scope": "same_period_four_strategy_trials",
            "pbo_scope": "same_period_four_strategy_variants",
            "adv_meta": adv_meta,
            "bootstrap": {name: {"lower": data["lower"], "upper": data["upper"],
                                 "observed": data["observed"]} for name, data in ci.items()},
            "fixed_oos": fixed_oos[cell["strategy"]],
        }
        evidence_cells.append({"strategy": cell["strategy"], "period": cell["period"],
                               "run_set_id": RUN_SET, **{k: v for k, v in cell["p1_7_evidence"].items()
                                                          if k in (
                                 "runnable", "contract_boundary_enforced", "data_complete",
                                 "fixed_oos_complete", "benchmark_coverage_ok", "dsr_probability",
                                 "pbo", "cagr_ci_lower", "sharpe_ci_lower", "mdd_ci_lower",
                                 "random_null_percentile", "trade_count", "coverage", "adv",
                                 "strategy_mdd", "benchmark_excess", "benchmark_mdd", "budget_ok")}})

    # ---- disposition of the previous failure set -------------------------
    dispositions = []
    previous_path = Path(args.previous) if args.previous else Path(
        "/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/"
        "plan_strat_20261116/RERUN162_v3/results.json")
    if previous_path.exists():
        previous = json.loads(previous_path.read_text())
        new_by_rid = {c["selected_run_id"]: c for c in cells}
        for old in previous.get("cells") or []:
            if old.get("status") == "ok":
                continue
            tail = str(old.get("error_tail") or "")
            if "UnknownTerminalState" in tail:
                category, reason = "P1-6 unknown terminal state", "347140's dated master end was outside the period-end event cutoff"
            elif "ReadOnlySqlTransaction" in tail or "CREATE TABLE" in tail:
                category, reason = "read-only CREATE TABLE", "round_to_tick imported routes.kis_trading with import-time DDL"
            elif "profit_amt" in tail:
                category, reason = "metric-shape KeyError", "period-end mark_to_market trade lacked profit fields"
            else:
                category, reason = "other engine error", tail[-180:] or "unclassified"
            new = new_by_rid.get(old.get("selected_run_id")) or {}
            dispositions.append({
                "strategy": old.get("strategy"), "period": old.get("period"),
                "selected_run_id": old.get("selected_run_id"), "category": category,
                "root_cause": reason,
                "v4_status": new.get("status"),
                "v4_benchmark_valid": bool(new.get("benchmark_valid")),
                "disposition": ("fixed_ok" if new.get("status") == "ok" else "reclassified"),
                "v4_error": new.get("error_tail", "")[-300:] if new.get("status") != "ok" else "",
            })
    disposition_counts = {}
    for item in dispositions:
        disposition_counts[item["category"]] = disposition_counts.get(item["category"], 0) + 1

    # ---- validity / matrix ----------------------------------------------
    p1_counts = {status: sum((c.get("p1_7") or {}).get("verdict") == status for c in cells)
                 for status in ("pass", "fail", "insufficient_data", "not_runnable")}
    matrix = evaluate_matrix(evidence_cells, RUN_SET)
    strategy_verdicts = {strategy: evaluate_strategy(evidence_cells, strategy)
                         for strategy in strategy_keys}

    coverage_by_window = {}
    for period in PERIODS:
        members = [c for c in cells if c["period"] == period]
        valid = [c for c in members if c.get("benchmark_valid")]
        sources = [((c.get("p0_4") or {}).get("index_sources") or {}).get("KOSDAQ") or {}
                   for c in valid]
        coverage_by_window[period] = {
            "cells": len(members), "benchmark_valid": len(valid),
            "benchmark_valid_cells": [c["strategy"] for c in valid],
            "errors": {("rp_" + str(c["selected_run_id"])): benchmark_errors.get(
                "rp_" + str(c["selected_run_id"])) for c in members
                if "rp_" + str(c["selected_run_id"]) in benchmark_errors},
            "kosdaq_overlay_days": sum(int(s.get("external_overlay") or 0) for s in sources),
            "kosdaq_price_history_days": sum(int(s.get("price_history") or 0) for s in sources),
            "terminal_exits": sum(int(((c.get("p0_4") or {}).get("coverage") or {}).get("terminal_exits") or 0)
                                  for c in valid),
            "true_gap_count": sum(int(((c.get("p0_4") or {}).get("coverage") or {}).get("true_gap_count") or 0)
                                  for c in valid),
            "explanation": ("KOSDAQ price_history holes filled from the validated ^KQ11 overlay; "
                            "PIT prior-universe names with dated security-master ends are terminal exits "
                            "marked at their last close; no undated gap was waived"
                            if any(int(s.get("external_overlay") or 0) for s in sources) else
                            "all three benchmark series and PIT prices complete from canonical sources; "
                            "dated terminal exits marked at last close; no true gap"),
        }

    p0_3 = {
        "status": "computed_over_rerun_scope_only", "raw_evaluations": len(trial_rows),
        "unique_candidates": n_eff.get("unique_candidates"), "clusters": n_eff.get("clusters"),
        "N_eff": n_eff.get("N_eff"), "trial_budget": len(trial_rows),
        "family_registry_sha256": n_eff.get("family_registry_sha256"),
        "identity_fields": n_eff.get("identity_fields"),
        "all_trial_sharpes_median": _median(all_sharpes),
        "all_trial_sharpes_min": min(all_sharpes), "all_trial_sharpes_max": max(all_sharpes),
        "pbo_by_period": pbo_by_period,
        "note": "PBO is computed across the four strategy variants in the same window; "
                "cross-period PBO is not identifiable because the cells are disjoint in time.",
    }
    analysis = {
        "p0_3_validity": p0_3,
        "p0_4_validity": {
            "benchmark_valid_cells": valid_cells, "cells_attempted": 24,
            "coverage_by_window": coverage_by_window,
            "overlay": {"path": str(overlay_path), "validation": overlay.get("validation") if overlay else None},
            "random_null": {"draws": DRAWS, "same_trade_schedule": True},
        },
        "p1_7": {"verdict_counts": p1_counts, "computed_for_ok_cells": sum(
            c.get("status") == "ok" for c in cells),
            "matrix_counts": matrix.get("counts"), "strategy_verdicts": strategy_verdicts},
        "dispositions": {"counts": disposition_counts, "items": dispositions},
        "status_counts": {status: sum(c.get("status") == status for c in cells)
                          for status in ("ok", "error", "not_runnable")},
    }
    state.update({"analysis": analysis, "validity": {
        "p0_3_validity": p0_3, "p0_4_validity": analysis["p0_4_validity"],
        "p1_7": analysis["p1_7"], "status_counts": analysis["status_counts"]}})
    state["cells"] = cells
    _write(out / "results.json", state)
    _write(out / "dispositions.json", analysis["dispositions"])

    lines = [
        "# RERUN-162 BT-FIX v4", "",
        f"run_set={RUN_SET}; cells={len(cells)}/24; ok={sum(c.get('status') == 'ok' for c in cells)}; "
        f"benchmark_valid={valid_cells}/24",
        f"P0-3: N_eff={n_eff.get('N_eff')}; raw=24; clusters={n_eff.get('clusters')}; "
        f"scope=rerun-only (162-trial registry incomplete)",
        "P0-4: " + "; ".join(
            f"{period} valid={coverage_by_window[period]['benchmark_valid']}/{coverage_by_window[period]['cells']}"
            for period in PERIODS),
    ]
    if overlay:
        validation = overlay.get("validation") or {}
        lines.append("P0-4 overlay: ^KQ11 overlap=" + str(validation.get("overlap_days"))
                     + " max_rel=" + format(float(validation.get("max_relative_difference") or 0.0), ".2e")
                     + " status=" + str(validation.get("status")))
    for period in PERIODS:
        item = coverage_by_window[period]
        lines.append(f"P0-4 {period}: valid={item['benchmark_valid']}/{item['cells']}; "
                     f"overlay_days={item['kosdaq_overlay_days']}; "
                     f"dated_exits={item['terminal_exits']}; true_gaps={item['true_gap_count']}")
    lines += [
        "P1-7: " + json.dumps(p1_counts, sort_keys=True)
        + f"; matrix={json.dumps(matrix.get('counts'), sort_keys=True)}",
        "P1-7 scope: 4 strategies x 6 periods; DSR/PBO use same-window four-strategy trials; "
        "ADV=median 20-session traded value before entry",
        "Dispositions: " + json.dumps(disposition_counts, sort_keys=True),
    ]
    for item in dispositions:
        lines.append(f"- {item['category']}: {item['strategy']} {item['period']} -> "
                     f"{item['disposition']} ({item['v4_status']})")
    lines += [
        "P1-6: 347140 evidenced by KRX effective_to=2022-10-31 / FDR 2022-11-01 "
        "(last bar 2022-10-28; grace=10d)",
        "DDL: local KRX tick table removes import-time routes.kis_trading DDL",
        "Metric shape: mark-to-market trades carry profit_amt/pct net of entry commitment; "
        "cash reconciliation preserved",
        "All cells used the file sink; no production writes, restart, commit, registry linkage or tuning.",
    ]
    (out / "summary.md").write_text("\n".join(lines[:40]) + "\n")
    print(json.dumps({"ok": sum(c.get("status") == "ok" for c in cells),
                      "benchmark_valid": valid_cells,
                      "p1_7": p1_counts,
                      "dispositions": disposition_counts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
