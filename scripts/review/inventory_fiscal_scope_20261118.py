#!/usr/bin/env python3
"""Read-only, deterministic inventory of UNKNOWN fiscal-month scope."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import csv
import io
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CLASSES = ("DECEMBER", "NON_DECEMBER", "REIT_6M", "PREFERRED_INHERIT", "UNAVAILABLE", "CONFLICT")
MONTH_RE = re.compile(r"^(0[1-9]|1[0-2])$")
TERMINAL = {"SAVED", "NO_DATA_013", "CORP_CODE_MISSING", "CORP_CODE_AMBIGUOUS", "INVALID_ACC_MT", "INVALID_RESPONSE", "DART_ERROR", "DUPLICATE_CORP", "FAILED_CLOSED"}

def _row_identity(target: Mapping[str, Any]) -> str:
    return digest({"field": str(target.get("field") or "fiscal_month"), "issuer": str(target.get("issuer") or target.get("stock_code") or ""), "period": str(target.get("period") or target.get("fiscal_period") or ""), "scope": str(target.get("scope") or "consolidated")})


def code(value: Any) -> str | None:
    text = "" if value is None else str(value).strip().upper()
    if text.isdigit():
        text = text.zfill(6)
    return text if re.fullmatch(r"[0-9A-Z]{1,6}", text) else None


def canon(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def digest(value: Any) -> str:
    return hashlib.sha256(canon(value).encode()).hexdigest()


def _canonical_bytes(text: str) -> bytes:
    """Return UTF-8 text with exactly one LF terminator and no line dirt."""
    body = text.rstrip(" \t\r\n")
    data = (body + "\n").encode("utf-8")
    if any(line.endswith((b" ", b"\t", b"\r")) for line in data.splitlines()):
        raise AssertionError("canonical artifact contains trailing whitespace")
    return data


def _month(record: Mapping[str, Any]) -> str | None:
    raw = record.get("acc_mt")
    text = "" if raw is None else str(raw).strip()
    if text.isdigit():
        text = text.zfill(2)
    return text if MONTH_RE.fullmatch(text) else None


def load_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    rows: list[dict[str, Any]] = []
    errors: list[str] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"line:{line_no}:malformed_json")
            continue
        if not isinstance(value, dict):
            errors.append(f"line:{line_no}:non_object")
            continue
        rows.append(value)
    return rows, errors


def _target_snapshot(raw: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    by_code: dict[str, list[dict[str, Any]]] = {}
    for row in raw:
        c = code(row.get("stock_code"))
        if c is None:
            continue
        by_code.setdefault(c, []).append(dict(row))
    conflicts: dict[str, str] = {}
    targets: list[dict[str, Any]] = []
    for c in sorted(by_code):
        values = {canon({k: v for k, v in row.items() if k != "stock_name"}) for row in by_code[c]}
        names = {str(row.get("stock_name") or "") for row in by_code[c]}
        if len(values) > 1 or len(names) > 1:
            conflicts[c] = "duplicate_target_conflict"
        target = sorted(by_code[c], key=lambda r: canon(r))[0]
        target["stock_code"] = c
        targets.append(target)
    return targets, conflicts


def build_inventory(targets: Sequence[Mapping[str, Any]], records: Sequence[Mapping[str, Any]], *, checkpoint_errors: Sequence[str] = ()) -> dict[str, Any]:
    ordered, target_conflicts = _target_snapshot(targets)
    by_code: dict[str, list[dict[str, Any]]] = {}
    for row in records:
        c = code(row.get("stock_code"))
        if c is not None:
            by_code.setdefault(c, []).append(dict(row))
    # A retry trail (ERROR -> SAVED) is not conflicting evidence.  Conflict is
    # reserved for two usable months, or two distinct terminal outcomes that
    # cannot be ordered from the checkpoint's append-only sequence.
    duplicate_conflicts: set[str] = set()
    for c, rows in by_code.items():
        months = {_month(r) for r in rows if str(r.get("status") or "") == "SAVED" and _month(r)}
        if len(months) > 1:
            duplicate_conflicts.add(c)
        elif not months:
            terminal_outcomes = {str(r.get("status") or "") for r in rows if str(r.get("status") or "") in TERMINAL}
            if len(terminal_outcomes) > 1:
                duplicate_conflicts.add(c)
    rows: list[dict[str, Any]] = []
    for target in ordered:
        c = target["stock_code"]
        evidence = by_code.get(c, [])
        rec = sorted(evidence, key=canon)[-1] if evidence else {}
        if c in target_conflicts or c in duplicate_conflicts:
            classification, reason = "CONFLICT", "duplicate_request_conflicting_evidence"
        elif str(target.get("fiscal_period") or "").upper() == "REIT_6M":
            classification, reason = "REIT_6M", "separate_reit_6m_policy"
        elif checkpoint_errors:
            classification, reason = "UNAVAILABLE", "malformed_checkpoint_evidence"
        elif not evidence:
            classification, reason = "UNAVAILABLE", "missing_checkpoint_evidence"
        elif any(str(x.get("status") or "") not in TERMINAL for x in evidence):
            classification, reason = "UNAVAILABLE", "non_terminal_or_stale_checkpoint"
        elif str(rec.get("status") or "") == "SAVED" and _month(rec):
            classification = "DECEMBER" if _month(rec) == "12" else "NON_DECEMBER"
            reason = "acc_mt_12" if classification == "DECEMBER" else "acc_mt_01_11"
        elif str(rec.get("status") or "") == "DUPLICATE_CORP":
            primary = code(rec.get("primary_stock_code"))
            p = by_code.get(primary or "", [])
            valid = [x for x in p if str(x.get("status") or "") == "SAVED" and _month(x)]
            classification, reason = (("PREFERRED_INHERIT", "preferred_issuer_valid_primary") if len(valid) == 1 else ("UNAVAILABLE", "preferred_primary_unavailable"))
        elif str(rec.get("status") or "") == "CORP_CODE_AMBIGUOUS":
            classification, reason = "CONFLICT", "ambiguous_corp_mapping"
        else:
            classification, reason = "UNAVAILABLE", str(rec.get("reason") or str(rec.get("status") or "invalid_evidence")).lower()
        provenance = {k: rec[k] for k in ("corp_code", "corp_match", "primary_stock_code", "http_attempts", "acc_mt", "endpoint", "response_status") if k in rec}
        evidence_class = "definition_conflict" if classification == "CONFLICT" else ("evidence_missing" if classification == "UNAVAILABLE" else "evidence_present")
        target_meta = {"field": str(target.get("field") or "fiscal_month"), "issuer": str(target.get("issuer") or c), "period": str(target.get("period") or target.get("fiscal_period") or ""), "scope": str(target.get("scope") or "consolidated")}
        rows.append({"row_id": _row_identity(target), **target_meta, "stock_code": c, "stock_name": str(target.get("stock_name") or ""), "classification": classification, "evidence_class": evidence_class, "source_status": "conflict" if evidence_class == "definition_conflict" else ("missing" if evidence_class == "evidence_missing" else "present"), "reason_code": reason, "source": "DART.company.json" if evidence else "inventory_target_snapshot", "status": str(rec.get("status") or "MISSING"), "provenance": provenance, "candidate_action": "HOLD", "apply_ready": False, "read_only": True, "db_writes": 0})
    counts = Counter(r["classification"] for r in rows)
    return {"schema": "financial_unresolved_inventory.v3", "read_only": True, "db_writes": 0, "apply_ready_candidates": [], "total_unknown_symbols": len(rows), "counts": {k: counts.get(k, 0) for k in CLASSES}, "target_snapshot_sha256": digest([{k: v for k, v in t.items()} for t in ordered]), "checkpoint_errors": sorted(checkpoint_errors), "symbols": rows}


def load_targets(path: Path | None) -> list[dict[str, Any]]:
    if path:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else value.get("targets", [])
    from db_compat import connect_primary_db
    conn = connect_primary_db(readonly=True)
    try:
        rows = conn.execute("""SELECT su.stock_code, su.stock_name, p.config_value
          FROM stock_universe su LEFT JOIN stock_collection_config m ON m.stock_code=su.stock_code AND m.config_key='fs_quirk:fiscal_month'
          LEFT JOIN stock_collection_config p ON p.stock_code=su.stock_code AND p.config_key='fs_quirk:fiscal_period'
          WHERE m.stock_code IS NULL OR m.config_value IS NULL OR m.config_value='' ORDER BY su.stock_code, su.stock_name""").fetchall()
        return [{"stock_code": r[0], "stock_name": r[1], "fiscal_period": r[2]} for r in rows]
    finally:
        conn.close()


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--targets-json", type=Path)
    p.add_argument("--checkpoint", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--csv-output", type=Path)
    p.add_argument("--resume", action="store_true", help="rebuild the same canonical artifacts; safe to rerun")
    args = p.parse_args(argv)
    records, errors = load_jsonl(args.checkpoint)
    report = build_inventory(load_targets(args.targets_json), records, checkpoint_errors=errors)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    args.output.write_bytes(_canonical_bytes(payload))
    if args.csv_output:
        fields = ("stock_code", "stock_name", "classification", "reason_code", "source", "status", "read_only", "db_writes", "provenance")
        buf = io.StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in report["symbols"]:
            item = dict(row)
            item["provenance"] = canon(item["provenance"])
            writer.writerow(item)
        args.csv_output.write_bytes(_canonical_bytes(buf.getvalue()))
    print(json.dumps({"output": str(args.output), "total_unknown_symbols": report["total_unknown_symbols"], "counts": report["counts"], "db_writes": 0, "checkpoint_errors": len(errors)}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
