#!/usr/bin/env python3
"""Deterministic, read-only OHLC source-discrepancy classifier.

The audit consumes a JSON array or JSONL export made by the existing
``check_price_vs_krx_daily.py`` read path.  It never opens a database and never
infers a corporate action from a price jump.  KRX is the canonical source for
domestic original-price OHLCV; KIS is provisional evidence only.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import date
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from price_integrity import price_band, suspension_marker_equivalent

AUDIT_VERSION = "ohlc-source-discrepancy-2026-11-18-v1"
SOURCE_DEFINITION = {
    "canonical": "stock_price_daily (KRX/public-data original-price OHLCV)",
    "stored": "price_history original-price OHLCV",
    "secondary": "collect_kis_ohlcv original-price daily bar; provisional until KRX confirmation",
    "date_key": "stock_code + YYYY-MM-DD; source bas_dt YYYYMMDD",
    "tolerance_krw": 0.5,
}


def _num(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _ohlcv(row, prefix):
    return tuple(_num(row.get(f"{prefix}_{name}")) for name in ("open", "high", "low", "close", "volume"))


def _diff_fields(left, right):
    names = ("open", "high", "low", "close", "volume")
    return [name for name, a, b in zip(names, left, right) if a is None or b is None or abs(a - b) > 0.5]


def classify(row):
    """Return exactly one fail-closed classification for one mismatch row."""
    code = str(row.get("stock_code", ""))
    day = str(row.get("date", ""))[:10]
    result = {"stock_code": code, "date": day, "source_ids": {
        "stored": row.get("stored_source_id", "price_history"),
        "krx": row.get("krx_source_id", "stock_price_daily"),
        "kis": row.get("kis_source_id"),
    }, "audit_version": AUDIT_VERSION}
    stored, krx, kis = _ohlcv(row, "stored"), _ohlcv(row, "krx"), _ohlcv(row, "kis")
    reasons = []
    if not code or len(day) != 10:
        reasons.append("invalid_key")
    if any(value is None for value in stored + krx):
        reasons.append("incomplete_ohlcv")
    if reasons:
        result.update(classification="invalid_incomplete", reason_codes=sorted(set(reasons)), fail_closed=True)
        return result
    if suspension_marker_equivalent(krx, stored):
        result.update(classification="known_etf_adjustment", reason_codes=["suspended_zero_ohlc_marker"], fail_closed=True)
        return result
    fields = _diff_fields(stored, krx)
    if not fields:
        result.update(classification="krx_confirmed", reason_codes=["krx_exact_match"], fail_closed=True)
        return result
    if row.get("instrument_kind") in {"ETF", "ETN"} or row.get("adjustment_evidence") is True:
        reasons.append("explicit_instrument_or_adjustment_evidence")
        result.update(classification="known_etf_adjustment", reason_codes=sorted(set(reasons)), fail_closed=True)
        return result
    if kis and not any(value is None for value in kis) and not _diff_fields(kis, stored) and _diff_fields(kis, krx):
        result.update(classification="unresolved", reason_codes=["kis_provisional_matches_stored", "krx_disagrees"], fail_closed=True)
        return result
    previous = _num(row.get("previous_close"))
    current = krx[3]
    if previous and current and previous > 0:
        lo, hi = price_band(day)
        ratio = current / previous
        if ratio < lo or ratio > hi:
            reasons.append("date_sensitive_band_breach_without_action_evidence")
    reasons.append("krx_mismatch_without_confirming_evidence")
    result.update(classification="unresolved", reason_codes=sorted(set(reasons)), fail_closed=True)
    return result


def load_rows(path):
    text = Path(path).read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def audit(rows):
    return sorted((classify(row) for row in rows), key=lambda r: (r["date"], r["stock_code"], json.dumps(r["source_ids"], sort_keys=True)))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="JSON array or JSONL mismatch export")
    parser.add_argument("--output", required=True, help="JSON report path")
    args = parser.parse_args(argv)
    rows = audit(load_rows(args.input))
    payload = {"audit_version": AUDIT_VERSION, "generated_on": date.today().isoformat(), "source_definition": SOURCE_DEFINITION, "rows": rows, "db_write_statements": 0}
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(rows), "output": str(args.output), "db_write_statements": 0}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
