"""Shared D&A policy helpers (no database access)."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path

TOLERANCE_KRW = 2_000_000

def close_enough(a, b, tolerance=TOLERANCE_KRW):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tolerance

def q4_from_annual_q3(annual, q3_cumulative):
    if annual is None or q3_cumulative is None:
        return None
    return float(annual) - float(q3_cumulative)

def fnguide_source(source):
    return "fnguide" in str(source or "").lower()

def should_write_fnguide(existing, incoming):
    return existing is None or (not close_enough(existing, incoming) and existing == 0)

def dart_fallback_source(source):
    return "dart_fallback" if not fnguide_source(source) else source

def record_dart_crosscheck(stock_code, year, quarter, field, dart_value, fnguide_value, output_dir="research_outputs"):
    path = Path(output_dir) / f"da_dart_crosscheck_{datetime.now():%Y%m%d}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"stock_code": str(stock_code), "year": year, "quarter": quarter,
                             "field": field, "dart_value": dart_value,
                             "fnguide_value": fnguide_value,
                             "difference": None if dart_value is None or fnguide_value is None else dart_value-fnguide_value,
                             "within_2m": close_enough(dart_value, fnguide_value)}, ensure_ascii=False) + "\n")
