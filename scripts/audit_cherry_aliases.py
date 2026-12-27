#!/usr/bin/env python3
"""Deterministic, read-only audit of unmatched cherry-reading mentions.

The input is a JSON array or JSONL export of unmatched mentions.  Universe
evidence is supplied as JSON/JSONL (stock_code, stock_name, optional aliases).
This command never imports the database layer and never writes match rows.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


CATEGORIES = ("historical_alias", "overseas_non_listed", "extraction_noise", "unresolved")
NOISE_CODES = {"empty_name", "too_short", "sentence_fragment", "punctuation_only", "numeric_only"}
OVERSEAS_CODES = {"overseas_suffix", "latin_name", "ticker_like"}


def norm(value: str) -> str:
    return re.sub(r"[\s\(\)（）·.,\-_/:&]+", "", str(value or "")).upper()


def read_records(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        value = json.loads(text or "[]")
        return value if isinstance(value, list) else value.get("mentions", [])
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def universe_index(rows: list[dict]) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    names: dict[str, set[str]] = {}
    codes: dict[str, set[str]] = {}
    for row in rows:
        code = str(row.get("stock_code") or "").zfill(6)
        name = str(row.get("stock_name") or "").strip()
        if not re.fullmatch(r"\d{6}", code) or not name:
            continue
        names.setdefault(norm(name), set()).add(code)
        codes.setdefault(code, set()).add(name)
        for alias in row.get("aliases") or row.get("historical_names") or []:
            names.setdefault(norm(alias), set()).add(code)
    return names, codes


def classify(row: dict, names: dict[str, set[str]]) -> dict:
    name = str(row.get("name") or row.get("company") or "").strip()
    n = norm(name)
    evidence: list[str] = []
    reasons: list[str] = []
    suggestion = None
    confidence = "low"
    candidates = names.get(n, set())
    if candidates:
        if len(candidates) == 1:
            suggestion = sorted(candidates)[0]
            return {**row, "name": name, "category": "historical_alias", "confidence": "high",
                    "reason_codes": ["unique_exact_universe_alias"],
                    "evidence_text": f"exact normalized alias is present in supplied universe: {name!r}",
                    "suggested_stock_code": suggestion}
        reasons.append("ambiguous_universe_alias")
        evidence.append(f"normalized name maps to multiple universe codes: {','.join(sorted(candidates))}")

    if not name:
        reasons.append("empty_name")
    elif re.fullmatch(r"[\W_]+", name, re.UNICODE):
        reasons.append("punctuation_only")
    elif re.fullmatch(r"\d+", name):
        reasons.append("numeric_only")
    elif len(n) < 2:
        reasons.append("too_short")
    elif len(name) >= 28 or re.search(r"(?:관련|전망|분석|매수|매도|오늘|내일|기자|뉴스|목표주가|종목)", name):
        reasons.append("sentence_fragment")
    elif re.search(r"(?:\.com|\.co\.|inc\.?$|corp\.?$|ltd\.?$|nasdaq|nyse|hkex|tse|adr$)", name, re.I):
        reasons.append("overseas_suffix")
    elif re.fullmatch(r"[A-Za-z][A-Za-z0-9 ._-]{1,15}", name):
        reasons.append("latin_name")
    elif re.fullmatch(r"[A-Za-z]{1,6}\d{1,5}", name):
        reasons.append("ticker_like")

    if reasons and set(reasons) <= NOISE_CODES:
        category, confidence = "extraction_noise", "high"
    elif reasons and set(reasons) & OVERSEAS_CODES:
        category, confidence = "overseas_non_listed", "medium"
    else:
        category, confidence = "unresolved", "low"
        if not reasons:
            reasons = ["no_exact_universe_evidence"]
    evidence.append(f"no stock code suggested; input name={name!r}")
    return {**row, "name": name, "category": category, "confidence": confidence,
            "reason_codes": sorted(set(reasons)), "evidence_text": "; ".join(evidence),
            "suggested_stock_code": suggestion}


def audit(mentions: list[dict], universe: list[dict]) -> dict:
    names, _ = universe_index(universe)
    rows = [classify(row, names) for row in mentions]
    rows.sort(key=lambda r: (str(r.get("key", "")), str(r.get("name", "")), json.dumps(r, ensure_ascii=False, sort_keys=True)))
    counts = {category: sum(row["category"] == category for row in rows) for category in CATEGORIES}
    return {"schema_version": "cherry_alias_audit.v1", "db_writes": 0, "total": len(rows),
            "counts": counts, "mentions": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="unmatched JSON or JSONL")
    parser.add_argument("--universe", required=True, type=Path, help="exact stock universe evidence JSON/JSONL")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    result = audit(read_records(args.input), read_records(args.universe))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"total": result["total"], "counts": result["counts"], "db_writes": 0}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
