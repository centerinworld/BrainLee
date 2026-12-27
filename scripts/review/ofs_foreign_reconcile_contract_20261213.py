#!/usr/bin/env python3
"""Validate OFS/foreign reconciliation rows before candidate emission.

This is deliberately pure and read-only: invalid rows are quarantined, never
turned into actionable corrections.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path

REQUIRED = ("stock_code", "year", "quarter", "report_type", "field", "source_path")
FOREIGN = {"foreign_currency", "foreign", "FX"}


def source_scope(source_path):
    """Return the unambiguous accounting scope encoded by source_path."""
    parts = str(source_path or "").replace("\\", "/").upper().split("/")
    scopes = {scope for part in parts for scope in ("CFS", "OFS")
              if scope in part}
    return scopes.pop() if len(scopes) == 1 else None

def validate(rows):
    out = []
    for row in rows:
        r = dict(row)
        reasons = []
        scope = str(r.get("report_type") or "").upper()
        if scope not in {"CFS", "OFS"}:
            reasons.append("missing_or_invalid_scope")
        if any(r.get(k) in (None, "") for k in REQUIRED):
            reasons.append("missing_period_or_source_evidence")
        path_scope = source_scope(r.get("source_path"))
        if path_scope is None:
            reasons.append("missing_source_scope_evidence")
        elif scope in {"CFS", "OFS"} and path_scope != scope:
            reasons.append("mixed_scope_evidence")
        if r.get("basis_report_type") and str(r["basis_report_type"]).upper() != scope:
            reasons.append("mixed_scope_evidence")
        currency = r.get("currency")
        is_foreign = r.get("is_foreign")
        if currency or is_foreign is True or currency in FOREIGN:
            if is_foreign is not True:
                reasons.append("foreign_currency_flag_missing")
            if not currency or not r.get("rate") or not r.get("rate_source"):
                reasons.append("foreign_currency_rate_provenance_missing")
        r["action"] = "QUARANTINE" if reasons else "CANDIDATE"
        r["reasons"] = sorted(set(reasons))
        out.append(r)
    return sorted(out, key=lambda r: tuple(str(r.get(k, "")) for k in REQUIRED))

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    rows = json.loads(a.input.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise SystemExit("input must be a JSON array")
    result = {"schema": "ofs_foreign_reconcile_contract.v1", "read_only": True,
              "db_writes": 0, "rows": validate(rows)}
    result["counts"] = {"candidate": sum(x["action"] == "CANDIDATE" for x in result["rows"]),
                         "quarantine": sum(x["action"] == "QUARANTINE" for x in result["rows"])}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(a.output), **result["counts"], "db_writes": 0}, sort_keys=True))

if __name__ == "__main__":
    main()
