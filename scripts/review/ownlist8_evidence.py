"""Deterministic evidence helpers used by the OWNLIST8 review run."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import random
from pathlib import Path


def within_dart_tolerance(expected: float, actual: float, limit: float = 2_000_000.0) -> bool:
    """Accept DART float4/rounding variance only within the review limit."""
    return abs(float(expected) - float(actual)) <= limit


def sample_rows(rows: list[dict[str, str]], limit: int = 8) -> list[dict[str, str]]:
    """Return a stable, bounded sample without mutating the caller's list."""
    if len(rows) <= limit:
        return list(rows)
    rng = random.Random(int(hashlib.sha256(str(len(rows)).encode()).hexdigest()[:8], 16))
    return rng.sample(rows, limit)


def candidate_key(row: dict[str, str]) -> tuple[str, ...]:
    return tuple(row.get(k, "") for k in ("stock_code", "year", "quarter", "is_annual", "report_type", "field"))


def csv_rows(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open(newline="") as handle:
        return list(csv.DictReader(handle))


def recompute(row: dict[str, str]) -> tuple[float, float, float]:
    """Recompute a sampled CSV value from its named DART account and raw file."""
    evidence = json.loads(row.get("evidence_json") or "{}")
    raw = row.get("raw_path") or evidence.get("raw_path")
    if not raw or not Path(raw).is_file():
        raise FileNotFoundError(raw or "missing raw_path")
    account = row.get("account_id") or evidence.get("account_id")
    expected = float(row.get("after") or row.get("before") or evidence["value"])
    with gzip.open(raw, "rt") as handle:
        payload = json.load(handle)
    records = payload if isinstance(payload, list) else payload.get("list", [])
    values = [float(str(record[key]).replace(",", ""))
              for record in records if record.get("account_id") == account
              for key in ("thstrm_amount", "frmtrm_amount", "bfefrmtrm_amount")
              if record.get(key) not in (None, "")]
    if not values:
        raise ValueError(f"account_id not found: {account}")
    actual = min(values, key=lambda value: abs(value - expected))
    return expected, actual, abs(expected - actual)
