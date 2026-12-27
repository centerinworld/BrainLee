#!/usr/bin/env python3
"""Fail-closed, read-only validator for corporate-action factor candidates.

This is deliberately upstream of ``corporate_action_events`` and the price
views.  It validates an artifact; it does not connect to a database or write a
factor, price, audit classification, or return-usability flag.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SCHEMA = "corporate_action_factor_evidence_guard.v1"
REQUIRED = ("event_type", "effective_date", "direction", "ratio", "source_id", "source_date")
COMPOUND_TYPES = {"compound", "ambiguous", "multiple", "compound_event"}


def _text(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(_text(v)[:10])
    except (TypeError, ValueError):
        return None


def _ratio(v: Any) -> float | None:
    try:
        x = float(v)
        return x if math.isfinite(x) and x > 0 else None
    except (TypeError, ValueError):
        return None


def _items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if not isinstance(payload, dict):
        raise ValueError("input must be a JSON object or array")
    for key in ("candidates", "rows", "events", "items"):
        if isinstance(payload.get(key), list) and payload[key]:
            return [x for x in payload[key] if isinstance(x, dict)]
    return [payload]


def _components(row: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("components", "events", "legs"):
        value = row.get(key)
        if isinstance(value, list):
            return [x for x in value if isinstance(x, dict)]
    return []


def _canonical(row: dict[str, Any]) -> dict[str, Any]:
    keys = ("stock_code", "event_type", "effective_date", "direction", "ratio",
            "source_id", "source_date", "source_digest",
            "source_available_date", "expected_factor", "observed_factor")
    return {k: row.get(k) for k in keys if row.get(k) is not None}


def evidence_hash(row: dict[str, Any]) -> str:
    raw = json.dumps(_canonical(row), ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _validate_one(row: dict[str, Any], as_of: date, max_age: int, *, component: bool = False) -> tuple[str, list[str], dict[str, Any]]:
    reasons: list[str] = []
    for key in REQUIRED:
        if row.get(key) in (None, ""):
            reasons.append(f"missing_{key}")
    event_type = _text(row.get("event_type")).lower()
    components = _components(row)
    if (event_type in COMPOUND_TYPES or row.get("compound") is True or row.get("ambiguous") is True) and not components:
        reasons.append("compound_incomplete_components")
    effective = _date(row.get("effective_date"))
    source = _date(row.get("source_date"))
    available = _date(row.get("source_available_date")) or source
    ratio = _ratio(row.get("ratio"))
    if row.get("direction") not in ("increase", "decrease", "up", "down", "dilutive", "accretive", "forward", "reverse"):
        if row.get("direction") not in (None, ""):
            reasons.append("invalid_direction")
    if row.get("ratio") not in (None, "") and ratio is None:
        reasons.append("invalid_ratio")
    if effective is not None and source is not None and source > effective:
        reasons.append("source_after_effective_date")
    if available is not None and available > as_of:
        reasons.append("source_not_available_as_of")
    if source is not None and as_of - source > timedelta(days=max_age):
        reasons.append("stale_source")
    # A source digest is required, and evidence_hash must be reproducible.  A
    # supplied hash is checked against the normalized event/evidence payload.
    if not _text(row.get("source_digest")):
        reasons.append("missing_source_digest")
    expected = _ratio(row.get("expected_factor"))
    observed = _ratio(row.get("observed_factor"))
    if expected is not None and ratio is not None and not math.isclose(expected, ratio, rel_tol=1e-9, abs_tol=1e-12):
        reasons.append("ratio_evidence_mismatch")
    if observed is not None and ratio is not None:
        # observed_factor is a price factor; direction evidence must still
        # explain it.  Reciprocal is accepted because sources use both bases.
        if not (math.isclose(observed, ratio, rel_tol=.05) or math.isclose(observed, 1.0 / ratio, rel_tol=.05)):
            reasons.append("observed_factor_mismatch")
    if expected is not None and observed is not None and not (
        math.isclose(expected, observed, rel_tol=.05) or math.isclose(expected, 1.0 / observed, rel_tol=.05)
    ):
        reasons.append("contradictory_ratios")
    if components:
        component_dates: list[date] = []
        for index, child in enumerate(components, 1):
            child_verdict, child_reasons, _ = _validate_one(child, as_of, max_age, component=True)
            if child_verdict != "accepted":
                reasons.extend(f"component_{index}_{reason}" for reason in child_reasons)
            child_date = _date(child.get("effective_date"))
            if child_date is None:
                reasons.append(f"component_{index}_missing_effective_date")
            else:
                component_dates.append(child_date)
        if component_dates != sorted(component_dates):
            reasons.append("component_order_conflict")
    elif event_type in COMPOUND_TYPES or row.get("compound") is True or row.get("ambiguous") is True:
        reasons.append("compound_incomplete_components")
    calc = evidence_hash(row)
    if row.get("evidence_hash") and row["evidence_hash"] != calc:
        reasons.append("evidence_hash_mismatch")
    if not _text(row.get("evidence_hash")):
        reasons.append("missing_evidence_hash")
    reasons = sorted(set(reasons))
    verdict = "accepted" if not reasons else "held"
    return verdict, reasons, {"evidence_hash": calc}


def validate(payload: Any, *, as_of: date, max_age: int) -> dict[str, Any]:
    results = []
    for row in _items(payload):
        verdict, reasons, extra = _validate_one(row, as_of, max_age)
        identity = {k: row.get(k) for k in ("stock_code", "event_date", "effective_date", "event_type") if row.get(k) is not None}
        results.append({**identity, "verdict": verdict, "reasons": reasons, **extra})
    results.sort(key=lambda r: tuple(str(r.get(k, "")) for k in ("stock_code", "effective_date", "event_type", "evidence_hash")))
    counts = {v: sum(r["verdict"] == v for r in results) for v in ("accepted", "held")}
    reason_counts: dict[str, int] = {}
    for r in results:
        for reason in r["reasons"]:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
    return {
        "schema": SCHEMA, "read_only": True, "db_writes": 0,
        "canonical_writes": 0, "price_writes": 0,
        "audit_classification_writes": 0, "return_usability_writes": 0,
        "as_of": as_of.isoformat(), "max_source_age_days": max_age,
        "counts": counts, "reason_counts": dict(sorted(reason_counts.items())),
        "results": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--as-of", required=True, help="PIT cutoff YYYY-MM-DD")
    ap.add_argument("--max-source-age-days", type=int, default=3650)
    args = ap.parse_args()
    if args.max_source_age_days < 0:
        ap.error("--max-source-age-days must be non-negative")
    payload = json.loads(args.input.read_text(encoding="utf-8"))
    as_of = _date(args.as_of)
    if as_of is None:
        ap.error("--as-of must be YYYY-MM-DD")
    output = validate(payload, as_of=as_of, max_age=args.max_source_age_days)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "counts": output["counts"], "reason_counts": output["reason_counts"]}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
