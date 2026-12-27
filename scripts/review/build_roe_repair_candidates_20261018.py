#!/usr/bin/env python3
"""Build a read-only, evidence-backed ROE repair candidate file.

Only rows whose average-equity formula matches FnGuide are selected.  This
script never opens PostgreSQL and never changes the source enrichment file.
The result is a review artifact, not an apply instruction.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--output-dir", default="research_outputs/valuation_reconciliation_20261018")
    args = ap.parse_args()
    source = Path(args.input)
    if not source.is_absolute():
        source = ROOT / source
    with source.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    candidates = []
    seen = set()
    excluded = {"not_match": 0, "already_same": 0, "invalid": 0, "duplicate": 0}
    for row in rows:
        key = (row.get("canonical_id"), row.get("year"), row.get("quarter"))
        if key in seen:
            excluded["duplicate"] += 1
            continue
        seen.add(key)
        # FnGuide is mandatory under the numeric-data policy. Naver is only a
        # secondary evidence column until an explicit policy decision promotes it.
        if row.get("decision") != "confirmed_formula_matches_fnguide":
            excluded["not_match"] += 1
            continue
        try:
            calculated = float(row["calculated_roe"])
            stored = float(row["stored_roe"])
            fnguide = float(row["fnguide_roe"])
            canonical_id = int(row["canonical_id"])
            source_row_id = int(row["source_row_id"])
        except (KeyError, TypeError, ValueError):
            excluded["invalid"] += 1
            continue
        if abs(stored - calculated) <= 0.005:
            excluded["already_same"] += 1
            continue
        out = dict(row)
        out.update({
            "canonical_id": canonical_id,
            "source_row_id": source_row_id,
            "repair_value_roe": round(calculated, 2),
            "evidence_fnguide_roe": fnguide,
            "action": "review_then_apply_with_backup_readback",
        })
        candidates.append(out)

    if len({(r["canonical_id"], r["year"], r["quarter"]) for r in candidates}) != len(candidates):
        raise RuntimeError("candidate key uniqueness check failed")

    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    # Multiple read-only batches can finish within one second; preserve every
    # artifact instead of allowing a later batch to overwrite an earlier one.
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    out_csv = out_dir / f"roe_repair_candidates_{ts}.csv"
    out_json = out_dir / f"roe_repair_candidates_{ts}.json"
    fields = list(candidates[0]) if candidates else list(rows[0]) + ["repair_value_roe", "evidence_fnguide_roe", "action"]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(candidates)
    payload = {
        "read_only": True,
        "source": str(source),
        "candidate_rows": len(candidates),
        "excluded": excluded,
        "output_csv": str(out_csv),
        "apply_allowed": False,
    }
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
