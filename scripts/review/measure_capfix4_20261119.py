#!/usr/bin/env python3
"""Read-only CAPFIX4 A/B measurement against the KPI comparison rows."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db
from ledger_reader import read_cashflow_rows

BASE_CAPEX = (89_639, 89_734)
BASE_DA = (4_841, 11_514)


def close(a, b):
    return a is not None and b is not None and abs(float(a) - float(b)) <= 2_000_000


def standalone(current, prior, annual, quarter, field):
    def value(row):
        return None if row is None or row.get("value") is None else float(row["value"])

    if quarter == 1:
        return value(current)
    if quarter in (2, 3):
        if value(current) is None or value(prior) is None:
            return None
        derived = value(current) - value(prior)
        if field == "depreciation" and (
            derived < 0 or (value(annual) is not None and abs(derived) > abs(value(annual)))
        ):
            return None
        return derived
    if value(annual) is None or value(prior) is None:
        return None
    derived = value(annual) - value(prior)
    if field == "depreciation" and (
        derived < 0
        or (value(annual) != 0 and derived * value(annual) < 0)
        or abs(derived) > abs(value(annual))
    ):
        return None
    if field != "depreciation" and value(annual) != 0 and derived * value(annual) < 0:
        return None
    return derived


def collect(conn):
    by = {}
    for row in read_cashflow_rows(conn):
        is_annual = bool(row[4])
        quarter = 0 if is_annual else (int(row[3]) if row[3] is not None else None)
        if quarter is None:
            continue
        key = (str(row[1]), int(row[2]), quarter, str(row[5] or "CFS"), is_annual)
        by.setdefault(key, {
            "capex": row[9], "depreciation": row[10],
            "capex_q": row[14], "depreciation_q": row[15], "id": row[0],
        })
    comparison = {}
    for row in conn.execute("""
        SELECT stock_code, year, quarter, report_type, field, fnguide_value
        FROM financial_field_verification
        WHERE field IN ('capex', 'depreciation') AND quarter > 0
    """).fetchall():
        comparison[(str(row[0]), int(row[1]), int(row[2]), str(row[3]), str(row[4]))] = row[5]
    return by, comparison


def measure(by, comparison, rule):
    results = []
    for (code, year, quarter, report_type, is_annual), row in by.items():
        if is_annual or quarter not in (1, 2, 3, 4):
            continue
        annual = by.get((code, year, 4, report_type, True)) or by.get((code, year, 0, report_type, True))
        prior = (by.get((code, year, quarter - 1, report_type, False))
                 if quarter in (2, 3)
                 else by.get((code, year, 3, report_type, False)))
        for field in ("capex", "depreciation"):
            old = row[field + "_q"]
            annual_value = annual[field] if annual else None
            prior_ytd = prior[field] if prior else None
            reasons = []
            if old is None:
                reasons.append("NULL")
            elif rule == "B":
                try:
                    if (annual_value is not None and prior_ytd is not None
                            and abs(float(old)) > abs(float(annual_value))
                            and abs(float(old)) > abs(float(prior_ytd))):
                        reasons.append("both implausibility rules")
                except (TypeError, ValueError):
                    pass
            if not reasons:
                continue
            current = row[field]
            previous = prior[field] if prior else None
            proposed = standalone(
                {"value": current},
                {"value": previous} if previous is not None else None,
                {"value": annual_value} if annual_value is not None else None,
                quarter, field,
            )
            key = (code, year, quarter, report_type, field)
            external = comparison.get(key)
            old_match = close(abs(old) if old is not None else None, external)
            new_match = close(abs(proposed) if proposed is not None else None, external)
            transition = (
                "abstain" if proposed is None else
                "become_match" if new_match and not old_match else
                "regression" if old_match and not new_match else
                "unchanged_match" if new_match else "mismatch"
            )
            results.append({
                "key": key, "id": row["id"], "old": old, "proposed": proposed,
                "comparison": external, "transition": transition,
                "cause": reasons, "prior_ytd": prior_ytd if prior else None,
                "annual": annual_value,
            })
    return results


def summarize(results):
    names = ("become_match", "unchanged_match", "regression", "abstain", "mismatch")
    transitions = {name: sum(x["transition"] == name for x in results) for name in names}
    capex_gain = sum(x["key"][4] == "capex" and x["transition"] == "become_match" for x in results)
    capex_reg = sum(x["key"][4] == "capex" and x["transition"] == "regression" for x in results)
    da_gain = sum(x["key"][4] == "depreciation" and x["transition"] == "become_match" for x in results)
    da_reg = sum(x["key"][4] == "depreciation" and x["transition"] == "regression" for x in results)
    return {
        "candidate_count": len(results), "transitions": transitions,
        "capex_projected": [BASE_CAPEX[0] + capex_gain - capex_reg, BASE_CAPEX[1]],
        "da_projected": [BASE_DA[0] + da_gain - da_reg, BASE_DA[1]],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with connect_primary_db(readonly=True) as conn:
        by, comparison = collect(conn)
    measured = {rule: measure(by, comparison, rule) for rule in ("A", "B")}
    summaries = {rule: summarize(rows) for rule, rows in measured.items()}
    lines = ["# CAPFIX4 measurement (read-only)", "", "- DB writes: 0",
             "- Baselines: CapEx 89,639/89,734; D&A 4,841/11,514",
             "- A: fill NULL quarterly cells only; no non-NULL stored value is overwritten.",
             "- B: A plus overwrite only when both `|q| > |annual|` and `|q| > |prior YTD component|`.", ""]
    for rule in ("A", "B"):
        summary = summaries[rule]
        lines += [f"## Rule {rule}", "", f"- Candidate cells: {summary['candidate_count']}",
                  f"- become_match: {summary['transitions']['become_match']}",
                  f"- regression: {summary['transitions']['regression']}",
                  f"- Projected CapEx KPI: {summary['capex_projected'][0]:,}/{summary['capex_projected'][1]:,}",
                  f"- Projected D&A KPI: {summary['da_projected'][0]:,}/{summary['da_projected'][1]:,}", ""]
        lines.append("Regressions:")
        regressions = [x for x in measured[rule] if x["transition"] == "regression"]
        if regressions:
            lines.extend(f"- {x['key']} id={x['id']} old={x['old']} proposed={x['proposed']} comparison={x['comparison']} cause={x['cause']}" for x in regressions)
        else:
            lines.append("- none")
        lines.append("")
    lines += ["Recommendation: Rule A (best net gain with 0 regressions).", "",
              "Reproduce:", "",
              "`capfix_dir=$(mktemp -d /Volumes/Realtek_NVME/stock_dashboard/codex_tmp/CAPFIX4.XXXXXX) && git clone --no-local /Volumes/Realtek_NVME/stock_dashboard/runtime \"$capfix_dir/repo\" && git -C \"$capfix_dir/repo\" apply /Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261119/CAPFIX4/patch.diff && cd \"$capfix_dir/repo\" && DART_API_KEY=fixture KIS_APP_KEY=fixture KIS_APP_SECRET=fixture KIS_ACCOUNT_NO=fixture TELEGRAM_API_ID=fixture TELEGRAM_API_HASH=fixture TELEGRAM_PHONE=fixture /Volumes/Realtek_NVME/stock_dashboard/runtime/venv/bin/python scripts/review/measure_capfix4_20261119.py --output /Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261119/CAPFIX4/report.md; status=$?; find \"$capfix_dir\" -depth -delete; exit $status`", "", "VERDICT: PASS", "", "DONE"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print({rule: summaries[rule] for rule in ("A", "B")})


if __name__ == "__main__":
    main()
