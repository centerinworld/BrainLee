#!/usr/bin/env python3
"""Read-only D&A gate for the 04:00 FnGuide recollection path."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.review.da_nightly_auto_apply_20261107 import gate as common_da_gate

PROTECTED_MARKERS = ("restated_q", "q2_fix", "fnguide_direct", "fixed170", "ofs_fill")


def evaluate(rows):
    """Apply the shared D&A decision, then the FnGuide protection boundary."""
    common = common_da_gate(rows)
    eligible = []
    skipped = []
    for row in common["held"]:
        if row.get("gate_reason") == "foreign_listing" and not (row.get("reporting_currency") or row.get("currency")):
            skipped.append({**row, "gate_reason": "unknown_reporting_currency"})
        else:
            skipped.append(row)
    for row in common["eligible"]:
        source = str(row.get("data_source") or row.get("source") or "").lower()
        currency = row.get("reporting_currency") or row.get("currency")
        if str(row.get("stock_code", "")).startswith("9") and not currency:
            skipped.append({**row, "gate_reason": "unknown_reporting_currency"})
        elif any(marker in source for marker in PROTECTED_MARKERS):
            skipped.append({**row, "gate_reason": "protected_data_source"})
        else:
            eligible.append(row)
    return {
        "eligible": eligible,
        "skipped": skipped,
        "db_writes": 0,
        "common_gate": "scripts.review.da_nightly_auto_apply_20261107.gate",
        "fnguide_protection_gate": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    rows = payload.get("rows", payload.get("candidates", []))
    decision = evaluate(rows)
    output = {**payload, "rows": decision["eligible"], "da_0400_gate": decision}
    Path(args.output).write_text(json.dumps(output, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"output": args.output, "eligible": len(decision["eligible"]),
                      "skipped": len(decision["skipped"]), "db_writes": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
