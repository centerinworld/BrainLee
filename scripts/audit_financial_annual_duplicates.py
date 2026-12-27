#!/usr/bin/env python3
"""Deterministic, fixture-only duplicate provenance audit (never writes production data)."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

IDENTITY = ("stock_code", "year", "quarter", "is_annual", "report_type", "field")
TABLE_FIELDS = {"financial_data": ("revenue", "operating_profit", "net_income", "total_assets", "total_equity"),
                "cash_flow_data": ("operating_cf", "investing_cf", "financing_cf", "free_cash_flow")}

def _canon(v):
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))

def _sha(v):
    return hashlib.sha256(_canon(v).encode()).hexdigest()

def audit(rows: dict[str, list[dict]]) -> dict:
    groups = defaultdict(list)
    errors = []
    for table, fields in TABLE_FIELDS.items():
        for row in rows.get(table, []):
            for required in ("stock_code", "year", "quarter", "is_annual", "report_type", "source", "source_revision"):
                if row.get(required) in (None, ""):
                    errors.append(f"{table}: missing provenance/identity {required}")
            for field in fields:
                if field in row:
                    key = (table,) + tuple(row.get(k) for k in IDENTITY[:-1]) + (field,)
                    groups[key].append(dict(row))
    if errors:
        raise ValueError("ambiguous input: " + "; ".join(sorted(set(errors))))
    out = {table: {"duplicate_group_count": 0, "identical_duplicate_group_count": 0,
                   "conflicting_revision_group_count": 0, "conflicting_value_group_count": 0, "groups": []}
           for table in TABLE_FIELDS}
    for key in sorted(groups, key=lambda x: tuple(str(v) for v in x)):
        members = sorted(groups[key], key=lambda r: (_canon(r.get("source")), _canon(r.get("source_revision")), int(r.get("id", 0))))
        if len(members) < 2:
            continue
        table = key[0]
        values = {_canon(m.get(key[-1])) for m in members}
        revisions = {_canon(m.get("source_revision")) for m in members}
        sources = {_canon(m.get("source")) for m in members}
        classification = "identical_duplicate" if len(values) == 1 and len(revisions) == 1 else (
            "conflicting_revision" if len(revisions) > 1 or len(sources) > 1 else "conflicting_value")
        group = {"key": dict(zip(IDENTITY, key[1:])), "classification": classification,
                 "row_count": len(members), "row_ids": [m.get("id") for m in members],
                 "provenance": [{"source": m["source"], "source_revision": m["source_revision"]} for m in members],
                 "values": [m.get(key[-1]) for m in members]}
        out[table]["groups"].append(group)
        out[table]["duplicate_group_count"] += 1
        out[table][classification + "_group_count"] += 1
    result = {"read_only": True, "db_writes": 0, "identity_key": list(IDENTITY), "tables": out}
    result["audit_sha256"] = _sha(result)
    return result

def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("fixture", type=Path); p.add_argument("--output", type=Path)
    a = p.parse_args(argv)
    try:
        result = audit(json.loads(a.fixture.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"REJECT: {exc}", file=sys.stderr); return 2
    blob = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if a.output: a.output.write_text(blob, encoding="utf-8")
    print(blob, end="")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
