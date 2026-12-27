#!/usr/bin/env python3
"""Read-only, deterministic audit of the six C2 fractional-price candidates.

Inputs are JSON arrays (or JSONL): candidates, existing security-master metadata,
and dated KRX evidence.  No price is changed and no adjustment is inferred from
a jump.  Only an ordinary equity with matching dated evidence and explicit basis
metadata can be proposed for reuse; every other row is held fail-closed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

EXCLUDED = {"ETF", "ETN", "REIT", "SPAC"}
VERSION = "c2-fractional-residual-audit-2026-11-18-v2"


def load(path):
    text = Path(path).read_text(encoding="utf-8").strip()
    if not text:
        return []
    return json.loads(text) if text.startswith("[") else [json.loads(x) for x in text.splitlines() if x.strip()]


def _code(row):
    return str(row.get("stock_code", row.get("code", ""))).strip()


def classify(candidate, metadata, evidence):
    code = _code(candidate)
    meta = metadata.get(code, {})
    kind = str(meta.get("instrument_kind", meta.get("stock_type", ""))).upper().strip()
    result = {"stock_code": code, "candidate_date": candidate.get("date"), "instrument_kind": kind or "UNKNOWN",
              "classification": "hold", "reuse_status": "not_usable", "reason_codes": [],
              "krx_evidence_status": "missing", "evidence_id": None}
    if kind in EXCLUDED or any(token in str(meta.get("stock_name", "")).upper() for token in EXCLUDED):
        result["reason_codes"].append("instrument_excluded_from_ordinary_equity_path")
        result["classification"] = "excluded"
        return result
    if kind not in {"COMMON", "COMMON_STOCK", "보통주", "ORDINARY_EQUITY"}:
        result["reason_codes"].append("ordinary_equity_metadata_not_confirmed")
        return result
    day = str(candidate.get("date", ""))[:10]
    matches = [row for row in evidence if _code(row) == code and str(row.get("date", ""))[:10] == day]
    if not matches:
        result["reason_codes"].append("dated_krx_evidence_missing")
        return result
    if len(matches) != 1:
        result["reason_codes"].append("dated_krx_evidence_ambiguous")
        return result
    ev = matches[0]
    result["krx_evidence_status"] = "matched"
    result["evidence_id"] = ev.get("evidence_id")
    if not ev.get("adjustment_status") or not ev.get("basis"):
        result["reason_codes"].append("explicit_adjustment_basis_metadata_missing")
        return result
    evidence_price = ev.get("candidate_price", ev.get("price"))
    if evidence_price != candidate.get("price"):
        result["reason_codes"].append("dated_krx_price_mismatch")
        return result
    result["classification"] = "ordinary_equity_reuse_candidate"
    result["reuse_status"] = "proposable_only"
    result["reason_codes"].append("dated_krx_evidence_and_basis_match")
    return result


def audit(candidates, metadata_rows, evidence):
    metadata = {_code(row): row for row in metadata_rows}
    rows = [classify(row, metadata, evidence) for row in candidates]
    rows.sort(key=lambda row: (str(row["candidate_date"]), row["stock_code"]))
    return {"schema": VERSION, "candidate_count": len(rows), "rows": rows,
            "db_write_statements": 0, "apply_performed": False}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--candidates", required=True)
    p.add_argument("--metadata", required=True)
    p.add_argument("--krx-evidence", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args(argv)
    report = audit(load(a.candidates), load(a.metadata), load(a.krx_evidence))
    Path(a.output).parent.mkdir(parents=True, exist_ok=True)
    Path(a.output).write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
