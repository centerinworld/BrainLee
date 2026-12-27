#!/usr/bin/env python3
"""Read-only C안 factor direction audit.

The source artifact currently retains six event-level candidates; the prior
184-row result only retained aggregate counts.  This tool refuses to invent
the missing event rows and emits an explicit scope-gap record.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def backward_factor(before_shares: float, after_shares: float, event_type: str) -> float:
    """Return the factor applied to the pre-event price.

    Merge N:1 => N; split 1:N => 1/N.  A bonus issue uses the same
    pre/post share-count ratio (old/new).  The factor is multiplied onto the
    price before the event by the backtest price-adjustment code.
    """
    if not before_shares or not after_shares:
        raise ValueError("share counts must be non-zero")
    if event_type == "bonus_issue":
        return float(before_shares) / float(after_shares)
    if event_type in {
        "capital_reduction", "stock_merge_or_reduction",
        "share_reduction_unclassified", "reverse_split", "stock_split",
        "company_split", "stock_split_and_merger",
    }:
        return float(before_shares) / float(after_shares)
    # Rights/issuance rows in the retained C45 artifact also carry an
    # old/new share-count ratio; preserve that ratio for audit purposes.
    if event_type in {"rights_issue", "rights_or_other_issue", "share_increase_unclassified"}:
        return float(before_shares) / float(after_shares)
    raise ValueError(f"unsupported event_type: {event_type}")


def main() -> None:
    source = ROOT / "research_outputs/c45e_factor_c_plan_20261107.json"
    doc = json.loads(source.read_text(encoding="utf-8"))
    rows = doc.get("candidates", [])
    from db_compat import connect_primary_db
    conn = connect_primary_db(readonly=True, timeout=120)
    audits = []
    for row in rows:
        before = row.get("shares_before")
        after = row.get("shares_after")
        event_type = row.get("event_type")
        new_factor = backward_factor(before, after, event_type) if before and after else None
        db = conn.execute(
            "SELECT id, backward_price_factor, evidence_rcept_no "
            "FROM corporate_action_events WHERE stock_code=%s AND event_date=%s "
            "ORDER BY id DESC LIMIT 1",
            (row.get("stock_code"), row.get("event_date")),
        ).fetchone()
        observed = row.get("observed_price_ratio", row.get("price_observed_ratio"))
        # event-after close / event-before close should be approximately 1/factor.
        expected_jump = (1.0 / new_factor) if new_factor else None
        audits.append({
            "stock_code": row.get("stock_code"),
            "event_date": row.get("event_date"),
            "event_type": event_type,
            "row_id": row.get("row_id"),
            "row_id": int(db[0]) if db else None,
            "before_factor": float(db[1]) if db and db[1] is not None else None,
            "after_factor": new_factor,
            "direction_reversed": (
                db is not None and db[1] is not None and new_factor is not None
                and abs(float(db[1]) - 1.0 / new_factor) < 1e-9
            ),
            "observed_price_jump": observed,
            "expected_price_jump_1_over_factor": expected_jump,
            "jump_relative_error": (
                abs(float(observed) / expected_jump - 1.0)
                if observed is not None and expected_jump else None
            ),
            "source": (db[2] if db and db[2] else None) or row.get("source"),
            "as_of": "2026-11-09",
        })

    candidate_rows = [
        {
            "table": "corporate_action_events",
            "row_id": a["row_id"],
            "field": "backward_price_factor",
            "before": a["before_factor"],
            "after": a["after_factor"],
            "source": "C안 share-count direction audit",
            "as_of": a["as_of"],
            "rcept_no": a["source"],
            "stock_code": a["stock_code"],
            "event_date": a["event_date"],
        }
        for a in audits if a["row_id"] is not None and a["after_factor"] is not None
    ]
    candidate_hash = hashlib.sha256(
        json.dumps(candidate_rows, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    out = {
        "read_only": True,
        "db_writes": 0,
        "source": str(source.relative_to(ROOT)),
        "source_scope": {
            "requested_event_count": 184,
            "event_level_rows_available": len(rows),
            "missing_event_level_rows": 184 - len(rows),
            "aggregate_counts_from_source": doc.get("counts", {}),
            "note": "178 event rows are not present in the retained artifact; no synthetic rows were created.",
        },
        "direction_rule": "pre-event price * factor; merge N:1=N; split 1:N=1/N",
        "bug_locations": [
            {"file": "scripts/review/build_c1_factor_fix_candidates_20261107.py", "line": 16, "issue": "after=1/share_ratio reverses an old/new share ratio"},
            {"file": "scripts/review/build_c1_factor_fix_candidates_v2_20261107.py", "line": 14, "issue": "factor=1/share_ratio reverses an old/new share ratio"},
            {"file": "scripts/prepare_c45_factor_input_20261107.py", "line": 7, "issue": "docstring states N:1 factor is 1/N although implementation returns old/new"},
        ],
        "composite_events": {"count": None, "status": "not computable from aggregate-only missing rows", "excluded": []},
        "audits": audits,
        "candidate_rows": candidate_rows,
        "candidate_hash": candidate_hash,
        "apply": "not requested; candidate only",
    }
    out_path = ROOT / "research_outputs/session1_factor_direction_dryrun_20261109.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(out_path), "available": len(rows), "candidate_hash": candidate_hash}, ensure_ascii=False))


if __name__ == "__main__":
    main()
