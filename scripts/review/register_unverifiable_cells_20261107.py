#!/usr/bin/env python3
"""Dry-run-first registration plan for financial_field_unverifiable.

No live table is created by this script.  --apply is fail-closed until a
consensus approval exists and is intentionally not used in this submission.
"""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs" / "unverifiable_category_v2_20261107.json"
LOCK_NAME = "stock_dashboard:financial_ledger_and_data_fix_log:v1"

def load() -> dict:
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    if data.get("db_writes") != 0:
        raise SystemExit("input is not read-only")
    if data.get("evidence_null_field_count") != 0:
        raise SystemExit("evidence contract failed")
    return data

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref")
    args = ap.parse_args()
    if args.apply and not args.approval_ref:
        raise SystemExit("--apply requires --approval-ref")
    data = load()
    rows = [r for r in data["candidates"] if r.get("registration_key_grain_ready")]
    result = {"mode": "apply" if args.apply else "dry-run", "input_sha256": hashlib.sha256(INPUT.read_bytes()).hexdigest(), "lock": LOCK_NAME, "candidate_rows": len(rows), "db_writes": 0, "approval_checked": False, "apply": False, "ddl": "not executed", "readback": "not executed"}
    if args.apply:
        # Deliberately fail closed until the consensus approvals table/contract
        # is queried by a separately approved applier.
        raise SystemExit("apply blocked: approvals lookup and DDL require consensus; use dry-run")
    print(json.dumps(result, ensure_ascii=False))

if __name__ == "__main__":
    main()
