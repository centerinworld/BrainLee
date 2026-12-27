#!/usr/bin/env python3
"""Apply evidence-backed annual CFS ROE repairs, dry-run by default.

The candidate CSV is produced by build_roe_repair_candidates_20261018.py.
Both ledger and canonical values are guarded by their expected current value;
any drift aborts before a write. Apply writes one transaction with JSON row
backups, an audit log, and an independent readback.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from scripts.review._wpaudit_guard import require_approval
from write_protection import safe_update


def _compute_roe(net_income: float, current_equity: float, previous_equity: float) -> float:
    denominator = (float(current_equity) + float(previous_equity)) / 2.0
    if denominator <= 0:
        raise ValueError("average equity must be positive")
    return float(net_income) * 100.0 / denominator


def _annual_ledger_mapping_valid(row: tuple, candidate: dict) -> bool:
    """Canonical q0 may legitimately point at its annual ledger twin stored as q4."""
    return (row[1] == candidate["stock_code"] and int(row[2]) == int(candidate["year"])
            and int(row[3]) in (0, 4) and row[4] == "CFS" and bool(row[5]))


def _load(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError("candidate CSV is empty")
    required = {"canonical_id", "source_row_id", "stock_code", "year", "quarter", "stored_roe", "repair_value_roe"}
    missing = required - set(rows[0])
    if missing:
        raise ValueError(f"candidate CSV missing columns: {sorted(missing)}")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", "--approval", dest="approval_ref", help="required with --apply; record the approval basis")
    ap.add_argument("--output-dir", default="research_outputs/valuation_reconciliation_20261018")
    args = ap.parse_args()
    approval_ref = require_approval(args.apply, args.approval_ref)
    source = Path(args.input)
    if not source.is_absolute():
        source = ROOT / source
    rows = _load(source)
    run_id = f"roe_repair_20261018_{uuid.uuid4().hex[:12]}"
    conn = connect_primary_db(readonly=not args.apply, timeout=120)
    result = {"run_id": run_id, "read_only": not args.apply, "input": str(source), "candidate_rows": len(rows), "approval_basis": approval_ref if args.apply else None}
    try:
        ids = [int(r["canonical_id"]) for r in rows]
        source_ids = [int(r["source_row_id"]) for r in rows]
        if len(set(ids)) != len(ids) or len(set(source_ids)) != len(source_ids):
            raise ValueError("duplicate canonical_id or source_row_id")
        canon = conn.execute(
            "SELECT id, source_row_id, stock_code, year, quarter, report_type, is_annual, roe, net_income, total_equity FROM canonical_financial_data WHERE id = ANY(%s)",
            (ids,),
        ).fetchall()
        ledger = conn.execute(
            "SELECT id, stock_code, year, quarter, report_type, is_annual, roe FROM financial_data WHERE id = ANY(%s)",
            (source_ids,),
        ).fetchall()
        by_c = {int(r[0]): r for r in canon}
        by_l = {int(r[0]): r for r in ledger}
        issues = []
        ready = []
        noop = 0
        for row in rows:
            row_issues = []
            cid, sid = int(row["canonical_id"]), int(row["source_row_id"])
            c, l = by_c.get(cid), by_l.get(sid)
            expected = float(row["stored_roe"])
            new = round(float(row["repair_value_roe"]), 2)
            if not c or not l:
                issues.append({"key": row["stock_code"], "year": row["year"], "reason": "missing_row"})
                continue
            if c[1] != sid or c[2] != row["stock_code"] or int(c[3]) != int(row["year"]) or int(c[4]) != int(row["quarter"]) or c[5] != "CFS" or not c[6]:
                row_issues.append({"key": row["stock_code"], "year": row["year"], "reason": "canonical_mapping_drift"})
            if c[7] is None:
                row_issues.append({"key": row["stock_code"], "year": row["year"], "reason": "canonical_value_drift", "actual": c[7], "expected": expected})
            if not _annual_ledger_mapping_valid(l, row):
                row_issues.append({"key": row["stock_code"], "year": row["year"], "reason": "ledger_mapping_drift"})
            # Use the same canonical representative-row basis as the plan builder.
            # Selecting a different duplicate ledger row here can create a false hold.
            previous = conn.execute(
                """SELECT total_equity
                   FROM canonical_financial_data
                  WHERE stock_code=? AND year=? AND is_annual=1 AND report_type='CFS'
                  ORDER BY CASE WHEN quarter=0 THEN 0 ELSE 1 END,
                           updated_at DESC NULLS LAST, id DESC
                  LIMIT 1""",
                (row["stock_code"], int(row["year"]) - 1),
            ).fetchone()
            if c[8] is None or c[9] is None or previous is None or previous[0] is None:
                row_issues.append({"key": row["stock_code"], "year": row["year"], "reason": "formula_inputs_missing"})
            else:
                calculated = _compute_roe(c[8], c[9], previous[0])
                if abs(calculated - new) > 0.005:
                    row_issues.append({"key": row["stock_code"], "year": row["year"], "reason": "candidate_formula_mismatch", "calculated": calculated, "csv_value": new})
            if row_issues:
                issues.extend(row_issues)
                continue
            if c[7] is not None and l[6] is not None and abs(float(c[7]) - new) <= 0.005 and abs(float(l[6]) - new) <= 0.005:
                noop += 1
            elif c[7] is not None and l[6] is not None and abs(float(c[7]) - expected) <= 0.005 and abs(float(l[6]) - expected) <= 0.005:
                ready.append(row)
            else:
                issues.append({"key": row["stock_code"], "year": row["year"], "reason": "value_drift", "canonical": c[7], "ledger": l[6], "expected": expected, "new": new})
        result.update({"canonical_rows": len(canon), "ledger_rows": len(ledger), "issues": issues, "blocked_rows": len({(i.get('key'), i.get('year')) for i in issues}), "noop_rows": noop, "planned_updates": len(ready)})
        if issues:
            result["pass"] = False
            return _write(result, args.output_dir)
        if not args.apply:
            result["pass"] = True
            return _write(result, args.output_dir)

        now = datetime.now(timezone.utc)
        backup = "financial_roe_repair_backup_20261018"
        conn.execute(f"CREATE TABLE IF NOT EXISTS {backup} (run_id text NOT NULL, table_name text NOT NULL, row_id bigint NOT NULL, old_roe double precision, new_roe double precision, row_snapshot jsonb NOT NULL, backed_up_at timestamptz NOT NULL, approval_basis text)")
        conn.execute(f"ALTER TABLE {backup} ADD COLUMN IF NOT EXISTS approval_basis text")
        updated = 0
        for row in ready:
            cid, sid = int(row["canonical_id"]), int(row["source_row_id"])
            new = round(float(row["repair_value_roe"]), 2)
            conn.execute(f"INSERT INTO {backup}(run_id, table_name, row_id, old_roe, new_roe, row_snapshot, backed_up_at, approval_basis) SELECT %s, 'financial_data', id, roe, %s, to_jsonb(financial_data), %s, %s FROM financial_data WHERE id = %s", (run_id, new, now, approval_ref, sid))
            conn.execute(f"INSERT INTO {backup}(run_id, table_name, row_id, old_roe, new_roe, row_snapshot, backed_up_at, approval_basis) SELECT %s, 'canonical_financial_data', id, roe, %s, to_jsonb(canonical_financial_data), %s, %s FROM canonical_financial_data WHERE id = %s", (run_id, new, now, approval_ref, cid))
            ledger_update = safe_update(conn, "financial_data", sid, {"roe": new}, writer=__name__)
            canonical_update = safe_update(conn, "canonical_financial_data", cid, {"roe": new, "updated_at": now}, writer=__name__)
            if not ledger_update.get("updated") or not canonical_update.get("updated"):
                raise RuntimeError("safe_update_rejected")
            updated += 2
        if updated != len(ready) * 2:
            conn.rollback()
            result.update({"updated_rows": updated, "pass": False, "error": "guarded update rowcount mismatch"})
            return _write(result, args.output_dir)
        conn.execute("INSERT INTO data_fix_log(fixed_at, table_name, scope, row_count, fix_rule, old_value_summary, new_value_summary, source, run_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)", (now, "financial_data + canonical_financial_data", "annual CFS ROE evidence-backed repair", len(ready), "average_equity_roe_matches_fnguide", "stored ROE", "rounded average-equity ROE", f"{source}; approval_basis={approval_ref}", run_id))
        conn.commit()
        ready_source_ids = [int(r["source_row_id"]) for r in ready]
        check_rows = conn.execute("SELECT f.id, f.stock_code, f.year, f.quarter, f.report_type, f.is_annual, f.roe, c.id, c.source_row_id, c.stock_code, c.year, c.quarter, c.report_type, c.is_annual, c.roe FROM financial_data f JOIN canonical_financial_data c ON c.source_row_id=f.id WHERE f.id=ANY(%s)", (ready_source_ids or [-1],)).fetchall()
        expected_by_source = {int(r["source_row_id"]): r for r in ready}
        mismatches = []
        for r in check_rows:
            candidate = expected_by_source.get(int(r[0]))
            mapping_ok = bool(candidate) and _annual_ledger_mapping_valid(tuple(r[i] for i in range(7)), candidate) \
                and int(r[8]) == int(r[0]) and r[9] == r[1] and int(r[10]) == int(r[2]) \
                and int(r[11]) == int(candidate["quarter"]) and r[12] == "CFS" and bool(r[13])
            expected = round(float(candidate["repair_value_roe"]), 2) if candidate else None
            value_ok = expected is not None and r[6] is not None and r[14] is not None and abs(float(r[6]) - expected) <= 0.005 and abs(float(r[14]) - expected) <= 0.005
            if not mapping_ok or not value_ok:
                mismatches.append({"source_row_id": int(r[0]), "ledger_roe": r[6], "canonical_roe": r[14], "expected": expected, "mapping_ok": mapping_ok})
        result.update({"updated_rows": updated, "post_readback_rows": len(check_rows), "post_readback_mismatches": mismatches, "pass": len(check_rows) == len(ready) and not mismatches})
        return _write(result, args.output_dir)
    except Exception:
        if args.apply:
            conn.rollback()
        raise
    finally:
        conn.close()


def _write(result: dict, output_dir: str) -> int:
    out = ROOT / output_dir
    out.mkdir(parents=True, exist_ok=True)
    if result.get("issues"):
        hold_path = out / f"roe_repair_hold_{result['run_id']}.csv"
        with hold_path.open("w", encoding="utf-8", newline="") as fh:
            fields = sorted({key for issue in result["issues"] for key in issue})
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            writer.writerows(result["issues"])
        result["hold_file"] = str(hold_path)
    path = out / f"{result['run_id']}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("pass") else 1


if __name__ == "__main__":
    raise SystemExit(main())
