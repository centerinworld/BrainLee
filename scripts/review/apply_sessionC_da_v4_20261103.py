#!/usr/bin/env python3
"""Session C D&A applier.

Fail-closed by design: the session-C input does not carry fresh FnGuide or
same-period DART evidence, and cache entries older than 30 days are not
accepted.  Therefore the default run records all candidates as
``skipped_unverified`` and performs no write.  ``--apply`` is additionally
guarded so that only rows with explicit fresh evidence can ever be written.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

INPUT = ROOT / "research_outputs/sessionC_da_cf_v4_20261103.json"
APPROVAL = "da_fnguide_apply_20261103_v2"
BACKUP = "cash_flow_data_backup_20261103_da_v4"
MAX_BATCH = 1000
MAX_CACHE_AGE = dt.timedelta(days=30)


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def parse_time(v):
    if not v:
        return None
    try:
        x = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return x if x.tzinfo else x.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--run-id", default="sessionC_da_apply_20261103_v4")
    args = ap.parse_args()
    blob = INPUT.read_bytes()
    src = json.loads(blob)
    rows = list(src["da"]["rows"])
    eligible = [r for r in rows if r.get("apply_eligible") is True]
    if len(eligible) > 4674:
        raise SystemExit("APPROVAL_SCOPE_EXCEEDED")
    generated = now_utc()
    conn = connect_primary_db(readonly=True, timeout=900)
    out_rows = []
    skipped_changed = 0
    skipped_unverified = 0
    # Fresh before read is done in the same read-only transaction/connection.
    for r in eligible:
        code, year, q, fs = str(r["stock_code"]), int(r["year"]), int(r["quarter"]), str(r["report_type"])
        db = conn.execute(
            "SELECT id, depreciation FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id",
            (code, year, q, fs),
        ).fetchall()
        before_input = r.get("cash_flow_data_before", r.get("db_value"))
        if len(db) != 1:
            reason = "missing_or_duplicate_cash_flow_data_row"
            skipped_changed += 1
            before = None if not db else [x[1] for x in db]
        else:
            row_id, before = int(db[0][0]), db[0][1]
            same = (before == before_input) or (before is not None and before_input is not None and float(before) == float(before_input))
            reason = None if same else "before_value_changed"
            if reason:
                skipped_changed += 1
        cache_at = parse_time(r.get("cache_fetched_at"))
        cache_fresh = cache_at is not None and generated - cache_at <= MAX_CACHE_AGE
        # No DART/FnGuide fresh payload is present in this artifact.  Do not
        # infer it from the cached target value.
        evidence_source = "fnguide_cache" if cache_fresh else None
        if reason is None and not cache_fresh:
            reason = "fresh_evidence_unavailable: cache_older_than_30_days_and_no_dart_payload"
            skipped_unverified += 1
        item = dict(r)
        item.update({
            "row_id": row_id if len(db) == 1 else None,
            "cash_flow_data_before_actual": before,
            "fresh_evidence": None,
            "evidence_source": evidence_source,
            "readback": None,
            "skip_reason": reason,
            "applied": False,
        })
        out_rows.append(item)
    by_id = defaultdict(list)
    for x in out_rows:
        if x["skip_reason"] is None and x.get("row_id") is not None:
            by_id[int(x["row_id"])].append(x)
    duplicate_target_cells = 0
    for rid, xs in by_id.items():
        if len(xs) > 1:
            duplicate_target_cells += len(xs)
            for x in xs:
                x["skip_reason"] = "duplicate_target_row_mapping"
                x["evidence_source"] = None
    skipped_unverified += duplicate_target_cells
    apply_rows = [x for x in out_rows if x["skip_reason"] is None]
    if args.apply and not apply_rows:
        raise SystemExit("NO_APPLYABLE_FRESH_EVIDENCE")
    batches = [{"batch": (i // MAX_BATCH) + 1, "cells": len(apply_rows[i:i + MAX_BATCH]), "applied": 0, "skipped": 0, "match_rate_before": None, "match_rate_after": None} for i in range(0, len(apply_rows), MAX_BATCH)]
    result = {
        "run_id": args.run_id,
        "mode": "apply" if args.apply else "dry-run",
        "approval_ref": APPROVAL,
        "input_sha256": hashlib.sha256(blob).hexdigest(),
        "generated_at": generated.isoformat(),
        "db_writes": 0,
        "backup_table": BACKUP,
        "backup_rows": 0,
        "source": "DART/FnGuide fresh evidence unavailable; stale cache refused",
        "rows": out_rows,
        "counts": {"eligible_input": len(eligible), "applyable_cache": len(apply_rows), "applied": 0, "skipped_changed": skipped_changed, "skipped_unverified": skipped_unverified, "duplicate_target_row_mapping": duplicate_target_cells, "readback_mismatch": 0},
        "batches": batches,
        "batch_plan": {"max_batch": MAX_BATCH, "batch_count": len(batches), "all_batches_within_limit": all(x["cells"] <= MAX_BATCH for x in batches)},
        "execution": {"before_recheck": "same read-only DB connection", "backup_required_before_write": True, "readback_required": True, "data_fix_log_required": True, "state_file": f"research_outputs/sessionC_da_apply_state_{args.run_id}.json"},
    }
    if args.apply:
        # Only the approved field/table is writable. Backup every candidate
        # cash_flow_data row before the first update, including rows skipped by
        # the gates, so the backup covers the complete target-row set.
        conn = connect_primary_db(readonly=False, timeout=900)
        conn.execute("CREATE TABLE IF NOT EXISTS cash_flow_data_backup_20261103_da_v4 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM cash_flow_data WHERE false")
        ids = sorted({int(x["row_id"]) for x in out_rows if x.get("row_id") is not None})
        for rid in ids:
            conn.execute(f"INSERT INTO {BACKUP} SELECT t.*, %s FROM cash_flow_data t WHERE t.id=%s AND NOT EXISTS (SELECT 1 FROM {BACKUP} b WHERE b.repair_run_id=%s AND b.id=t.id)", (args.run_id, rid, args.run_id))
        conn.commit()
        result["backup_rows"] = len(ids)
        result["db_writes"] = len(ids)
        for batch_no, start in enumerate(range(0, len(apply_rows), MAX_BATCH), 1):
            batch = apply_rows[start:start + MAX_BATCH]
            before_match = sum(1 for x in batch if x["cash_flow_data_before_actual"] == x["fnguide_direct_value"])
            result["batches"][batch_no - 1]["match_rate_before"] = before_match / len(batch) if batch else None
            try:
                for x in batch:
                    cur = conn.execute("SELECT depreciation FROM cash_flow_data WHERE id=%s FOR UPDATE", (int(x["row_id"]),)).fetchone()
                    if cur is None or cur[0] != x["cash_flow_data_before_actual"]:
                        raise RuntimeError(f"READ_BEFORE_DRIFT id={x['row_id']}")
                    conn.execute("UPDATE cash_flow_data SET depreciation=%s, data_source=COALESCE(data_source,'') || ' +fnguide_direct_da_20261103', updated_at=CURRENT_TIMESTAMP WHERE id=%s", (float(x["fnguide_direct_value"]), int(x["row_id"])))
                    conn.execute("INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)", ("cash_flow_data", f"{x['stock_code']}/{x['year']}Q{x['quarter']}/{x['report_type']}/depreciation/id={x['row_id']}", "D&A FnGuide direct; approval_ref=" + APPROVAL, str(x["cash_flow_data_before_actual"]), str(x["fnguide_direct_value"]), "fnguide_cache; approval_ref=" + APPROVAL, args.run_id))
                bad = [x for x in batch if conn.execute("SELECT depreciation FROM cash_flow_data WHERE id=%s", (int(x["row_id"]),)).fetchone()[0] != x["fnguide_direct_value"]]
                if bad:
                    raise RuntimeError(f"READBACK_FAIL count={len(bad)}")
                conn.commit()
                for x in batch:
                    x["readback"] = x["fnguide_direct_value"]
                    x["applied"] = True
                result["batches"][batch_no - 1].update({"applied": len(batch), "skipped": 0, "match_rate_after": 1.0})
                result["counts"]["applied"] += len(batch)
            except BaseException as exc:
                result["batches"][batch_no - 1]["error"] = f"{type(exc).__name__}: {exc}"
                conn.rollback()
                result["counts"]["readback_mismatch"] += len(batch)
                result["batches"][batch_no - 1]["match_rate_after"] = None
                break
        conn.close()
        result["cell_updates"] = result["counts"]["applied"]
        result["data_fix_log_rows"] = result["counts"]["applied"]
        result["db_writes"] = result["backup_rows"] + result["cell_updates"] + result["data_fix_log_rows"]
    out = ROOT / f"research_outputs/sessionC_da_apply_{args.run_id}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    (ROOT / f"research_outputs/sessionC_da_apply_state_{args.run_id}.json").write_text(json.dumps({"run_id": args.run_id, "completed": True, "db_writes": result["db_writes"], "next_batch": None}, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"mode": result["mode"], "run_id": args.run_id, "eligible": len(eligible), "applied": result["counts"]["applied"], "skipped_changed": skipped_changed, "skipped_unverified": skipped_unverified, "readback_mismatch": result["counts"]["readback_mismatch"], "backup_table": BACKUP, "backup_rows": result["backup_rows"], "db_writes": result["db_writes"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
