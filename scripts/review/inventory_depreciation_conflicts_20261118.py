#!/usr/bin/env python3
"""Read-only, deterministic inventory of C14 depreciation candidates.

The entrypoint deliberately accepts a materialized input file.  It does not
open a database connection and has no apply mode; this keeps inventory and
numeric application separate.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REQUIRED = ("stock", "year", "statement_scope", "period", "field",
            "source_definition", "reporting_currency", "unit", "evidence_state")
GROUP_KEYS = REQUIRED
SCOPES = {"CFS", "OFS"}
PERIODS = {"quarter", "YTD", "annual"}


def _missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def hold_reasons(row: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    for key in REQUIRED:
        if _missing(row.get(key)):
            reasons.append(f"MISSING_{key.upper()}")
    if reasons:
        return reasons
    if str(row["statement_scope"]).upper() not in SCOPES:
        reasons.append("UNKNOWN_STATEMENT_SCOPE")
    if str(row["period"]) not in PERIODS:
        reasons.append("UNKNOWN_PERIOD")
    if str(row["unit"]).strip().lower() in {"unknown", "?", "n/a", "na"}:
        reasons.append("UNIT_UNPROVEN")
    if str(row["reporting_currency"]).strip().lower() in {"unknown", "?", "n/a", "na"}:
        reasons.append("REPORTING_CURRENCY_UNPROVEN")
    if str(row["source_definition"]).strip().lower() in {"unknown", "?", "ambiguous"}:
        reasons.append("ASSET_DEFINITION_AMBIGUOUS")
    if any(token in str(row["source_definition"]).strip().lower()
           for token in ("intangible", "bad debt", "contract cost", "deferred revenue", "prepaid land")):
        reasons.append("EXCLUDED_ASSET_CLASS")
    if str(row["evidence_state"]).strip().lower() in {"missing", "none", "unavailable", "unknown"}:
        reasons.append("EVIDENCE_MISSING")
    return sorted(set(reasons))


def inventory(rows: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[tuple[str, ...], dict[str, Any]] = {}
    held = Counter()
    for row in rows:
        reasons = hold_reasons(row)
        status = "HOLD" if reasons else "CANDIDATE"
        key = tuple(str(row.get(k, "")) for k in GROUP_KEYS)
        if key not in groups:
            groups[key] = {k: row.get(k) for k in GROUP_KEYS}
            groups[key].update({"count": 0, "statuses": Counter(), "hold_reasons": Counter()})
        group = groups[key]
        group["count"] += 1
        group["statuses"][status] += 1
        for reason in reasons:
            group["hold_reasons"][reason] += 1
            held[reason] += 1
    output_groups = []
    for group in sorted(groups.values(), key=lambda g: tuple(str(g.get(k, "")) for k in GROUP_KEYS)):
        group["statuses"] = dict(sorted(group["statuses"].items()))
        group["hold_reasons"] = dict(sorted(group["hold_reasons"].items()))
        output_groups.append(group)
    return {"schema": "c14_depreciation_conflict_inventory.v2", "read_only": True,
            "input_rows": len(rows), "group_count": len(output_groups),
            "held_rows": sum(g["statuses"].get("HOLD", 0) for g in output_groups),
            "hold_reason_counts": dict(sorted(held.items())), "groups": output_groups}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    rows = payload if isinstance(payload, list) else payload.get("rows")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise SystemExit("input must be a JSON list or {\"rows\": [...]}")
    result = inventory(rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
