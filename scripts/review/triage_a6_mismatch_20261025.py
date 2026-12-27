#!/usr/bin/env python3
"""Read-only triage of the latest A6 mismatch artifact."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs/a6_align_raw_restatement_20261024.json"
OUTPUT = ROOT / "research_outputs/a6_mismatch_triage_20261025.json"


def bucket(rate):
    if rate is None:
        return "no_rate"
    if rate <= 0.01:
        return "0_1pct"
    if rate <= 0.10:
        return "1_10pct"
    if rate <= 1.0:
        return "10_100pct"
    return "over_100pct"


def main():
    src = json.loads(INPUT.read_text(encoding="utf-8"))
    rows = src.get("mismatch_candidates", [])
    field_counts = Counter()
    rate_counts = Counter()
    source_counts = Counter()
    candidates = []
    for row in rows:
        fields = row.get("fields", {})
        mismatch_fields = []
        for field, detail in fields.items():
            if detail.get("classification") == "MISMATCH":
                mismatch_fields.append(field)
                field_counts[field] += 1
                rate_counts[f"{field}:{bucket(detail.get('minimum_difference_rate'))}"] += 1
        source = row.get("data_source") or "(null)"
        source_counts[source] += 1
        candidates.append({
            "stock_code": row.get("stock_code"),
            "year": row.get("year"),
            "row_classification": row.get("row_classification"),
            "data_source": source,
            "mismatch_fields": mismatch_fields,
            "fields": fields,
            "human_review_required": True,
            "db_write": False,
        })
    out = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "db_writes": 0,
        "input_artifact": str(INPUT),
        "input_checked_at": src.get("checked_at"),
        "input_sha256_note": "compute sha256 of input artifact independently",
        "mismatch_row_count": len(rows),
        "mismatch_field_counts": dict(field_counts),
        "difference_rate_buckets": dict(rate_counts),
        "data_source_counts": dict(source_counts),
        "human_review_candidates": candidates,
        "review_rule": "Do not update DB; confirm account basis, CFS/OFS, unit, and restatement evidence against FnGuide/Naver/DART before any apply.",
    }
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"mismatch_rows": len(rows), "field_counts": dict(field_counts), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
