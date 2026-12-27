#!/usr/bin/env python3
"""Read-only, fail-closed audit of quarantined price-jump rows.

This command reports whether an existing ``price_jump_audit`` row has enough
point-in-time corporate-action evidence to be considered for a future,
separately approved reuse.  It never updates the audit table or canonical
views; every pending row remains ``return_usable=0``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db_utils import connect_stock_db  # noqa: E402

DEFAULT_OUTPUT = ROOT / "research_outputs" / "price_jump_reuse_gate_20261118.json"
PENDING = "corporate_action_pending_confirmation"
SCHEMA = "price_jump_corp_action_reclass/v1"


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def classify_pending(row, evidence_rows):
    """Return a deterministic verdict and explicit fail-closed reason codes."""
    reasons = []
    evidence_refs = []
    if not evidence_rows:
        reasons.append("EVIDENCE_MISSING")
    if len(evidence_rows) > 1:
        reasons.append("EVIDENCE_AMBIGUOUS")

    exact = [e for e in evidence_rows if _text(e["event_date"])[:10] == _text(row["event_date"])[:10]]
    if not exact and evidence_rows:
        reasons.append("EVENT_DATE_MISMATCH")
    evidence = exact[0] if len(exact) == 1 else None
    if evidence is not None:
        event_key = evidence["event_key"] if "event_key" in evidence.keys() else None
        evidence_refs.append({"source": "corporate_action_events", "key": event_key or evidence["evidence_rcept_no"]})
        if evidence["evidence_report_name"]:
            evidence_refs.append({"source": "dart_disclosures", "key": evidence["evidence_rcept_no"]})
        if _text(evidence["adjustment_status"]) != "factor_confirmed":
            reasons.append("EVIDENCE_NOT_CONFIRMED")
        if evidence["backward_price_factor"] is None:
            reasons.append("FACTOR_MISSING")
        if not _text(evidence["evidence_report_name"]):
            reasons.append("SOURCE_REPORT_MISSING")
        if not _text(evidence["evidence_rcept_no"]):
            reasons.append("SOURCE_ID_MISSING")
        if evidence["disclosure_rcept_dt"] is None:
            reasons.append("SOURCE_RECORD_MISSING")
        elif _text(evidence["disclosure_rcept_dt"])[:10].replace(".", "-") > _text(row["event_date"])[:10]:
            reasons.append("SOURCE_NOT_POINT_IN_TIME")
        else:
            try:
                filed = date.fromisoformat(_text(evidence["disclosure_rcept_dt"])[:10].replace(".", "-"))
                event = date.fromisoformat(_text(row["event_date"])[:10])
                if (event - filed).days > 365:
                    reasons.append("SOURCE_STALE")
            except ValueError:
                reasons.append("SOURCE_DATE_INVALID")
        if row["price_ratio"] is None:
            reasons.append("JUMP_RATIO_MISSING")
        elif evidence["backward_price_factor"] is not None:
            factor = float(evidence["backward_price_factor"])
            ratio = float(row["price_ratio"])
            candidates = (factor, 1.0 / factor if factor else 0.0)
            if not any(abs(c - ratio) / max(abs(ratio), 0.01) <= 0.05 for c in candidates):
                reasons.append("FACTOR_JUMP_MISMATCH")

    # A single, dated, source-backed and factor-matching event is a confirmed
    # corporate action for audit purposes. This never changes return_usable.
    if not reasons and evidence is not None:
        classification = "confirmed_corporate_action"
    else:
        classification = "unresolved_active_common"
    reasons.append("JUMP_ONLY_INFERENCE_FORBIDDEN")
    return {
        "classification": classification,
        # Classification is an audit finding only. The existing reuse gate
        # remains held until a separate approval changes the canonical layer.
        "eligibility": "held",
        "reason_codes": sorted(set(reasons)),
        "evidence_id": evidence["evidence_rcept_no"] if evidence is not None else None,
        "evidence_refs": evidence_refs,
    }


def _fingerprint(rows):
    payload = [
        {"stock_code": str(r["stock_code"]), "event_date": str(r["event_date"]),
         "price_ratio": r["price_ratio"], "return_usable": int(r["return_usable"])}
        for r in rows
    ]
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def audit(conn):
    conn.row_factory = getattr(conn, "row_factory", None)
    rows = conn.execute(
        """SELECT stock_code,event_date,price_ratio,return_usable
             FROM price_jump_audit
            WHERE classification=?
            ORDER BY stock_code,event_date""", (PENDING,)
    ).fetchall()
    results = []
    for row in rows:
        evidence_rows = conn.execute(
            """SELECT c.event_date,c.adjustment_status,c.backward_price_factor,
                      c.evidence_report_name,c.evidence_rcept_no,d.rcept_dt AS disclosure_rcept_dt,
                      c.stock_code || ':' || c.event_date || ':' || c.id AS event_key
                 FROM corporate_action_events c
                 LEFT JOIN dart_disclosures d
                   ON d.stock_code=c.stock_code AND d.rcept_no=c.evidence_rcept_no
                WHERE c.stock_code=? AND c.event_date=?
                ORDER BY c.event_date,c.event_type,c.id""",
            (row["stock_code"], row["event_date"]),
        ).fetchall()
        decision = classify_pending(row, evidence_rows)
        results.append({
            "stock_code": row["stock_code"],
            "event_date": row["event_date"],
            "eligibility": decision["eligibility"],
            "classification": decision["classification"],
            "reason_codes": decision["reason_codes"],
            "evidence_id": decision["evidence_id"],
            "evidence_refs": decision["evidence_refs"],
            "return_usable_before": int(row["return_usable"]),
            "return_usable_after": 0,
        })
    return {
        "schema": SCHEMA,
        "input": {"source": "price_jump_audit", "where": "classification=corporate_action_pending_confirmation",
                  "fingerprint": _fingerprint(rows), "fingerprint_algorithm": "sha256(canonical-json-v1)"},
        "pending_classification": PENDING,
        "candidate_count": len(results),
        "eligible_count": sum(r["eligibility"] == "eligible" for r in results),
        "held_count": sum(r["eligibility"] == "held" for r in results),
        "rows": results,
        "writes": 0,
        "promotion_performed": False,
        "zero_write": {"db_writes": 0, "canonical_prices_changed": 0, "return_usable_changed": 0,
                       "production_tables_written": [], "read_only_connection": True},
        "classification_counts": {k: sum(r["classification"] == k for r in results)
                                   for k in sorted({r["classification"] for r in results})},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    conn = connect_stock_db(readonly=True, timeout=1800)
    try:
        report = audit(conn)
    finally:
        conn.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
