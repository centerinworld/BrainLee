from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock

ROOT = Path(__file__).resolve().parents[2]
TS = ROOT / "research_outputs/session1_total_shares_v16_20261104.json"
DA = ROOT / "research_outputs/sessionC_da_revert_v6_20261104.json"
OUT = ROOT / "research_outputs/fixlog_backfill_applied_20261106.json"
BATCH = 1000
BACKFILL_APPROVAL = "agent_consensus_20261106_fixlog_backfill_20261106_v3"
TS_SHA = "5f489d883e5eceef1fa1631e3a81b6452337fb6e65f8f18ddecb952eb3d41607"
DA_SHA = "cd799ae84dde43d9dfcd6863e36f267df1e7c4b324f34042980dfd9af7321069"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def ledger_snapshot(conn):
    counts = {}
    hashes = {}
    for table, key in (("financial_data", "id"), ("cash_flow_data", "id")):
        counts[table] = int(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
        # Hash the complete value-bearing ledger rows, ordered by primary key.
        h = hashlib.sha256()
        cur = conn.execute(f"SELECT * FROM {table} ORDER BY {key}")
        for row in cur.fetchall():
            h.update(repr(tuple(row)).encode("utf-8"))
            h.update(b"\n")
        hashes[table] = h.hexdigest()
    return {"row_counts": counts, "value_hashes": hashes}


def main() -> None:
    actual = {"session1_total_shares_v16_20261104.json": sha256(TS), "sessionC_da_revert_v6_20261104.json": sha256(DA)}
    expected = {"session1_total_shares_v16_20261104.json": TS_SHA, "sessionC_da_revert_v6_20261104.json": DA_SHA}
    if actual != expected:
        raise SystemExit(json.dumps({"status": "ABORTED", "reason": "hash_guard_failed", "actual": actual, "expected": expected}, ensure_ascii=False))
    ts = json.loads(TS.read_text())
    da = json.loads(DA.read_text())
    records = []
    for x in ts["candidate_cells"]:
        records.append({
            "table_name": "financial_data", "scope": f"row_id={x['financial_id']};column=total_shares",
            "fix_rule": "post-recording only; original total_shares v16 NULL-fill",
            "old_value_summary": json.dumps({"before": x.get("before"), "source": "stock_price_daily.shares"}, ensure_ascii=False),
            "new_value_summary": json.dumps({"after": x.get("after"), "as_of": x.get("as_of")}, ensure_ascii=False),
            "source": "approval_ref=agent_consensus_20261104_total_shares_fill_20261104_v16; backfill_approval=" + BACKFILL_APPROVAL,
            "run_id": "total_shares_fill_v16_20261104_apply_20261104",
        })
    for x in da["candidates"]:
        records.append({
            "table_name": "cash_flow_data", "scope": f"row_id={x['row_id']};column={x['column']}",
            "fix_rule": "post-recording only; original D&A restore v6",
            "old_value_summary": json.dumps({"before_c4_wrong": x.get("before")}, ensure_ascii=False),
            "new_value_summary": json.dumps({"after": x.get("after"), "backup_table": "cash_flow_data_backup_20261104_da_revert_v6"}, ensure_ascii=False),
            "source": "restore_from_backup:cash_flow_data_backup_20261103_da_v4; parent=65884; approval_ref=agent_consensus_20261104_da_revert_20261104_v6; backfill_approval=" + BACKFILL_APPROVAL,
            "run_id": "da_revert_20261104_v6",
        })
    conn = connect_primary_db(timeout=900, readonly=False)
    batches = []
    try:
        acquire_global_write_lock(conn)
        before_log = tuple(conn.execute("SELECT count(*),max(id) FROM data_fix_log").fetchone())
        ledger_before = ledger_snapshot(conn)
        for start in range(0, len(records), BATCH):
            batch = records[start:start + BATCH]
            conn.execute("BEGIN")
            batch_scopes = [r["scope"] for r in batch]
            batch_run_ids = sorted({r["run_id"] for r in batch})
            existing_keys = {(str(x[0]), str(x[1])) for x in conn.execute(
                "SELECT run_id,scope FROM data_fix_log WHERE run_id = ANY(%s) AND scope = ANY(%s)",
                (batch_run_ids, batch_scopes),
            ).fetchall()}
            inserted_ids = []
            inserted_records = []
            for rec in batch:
                if (rec["run_id"], rec["scope"]) in existing_keys:
                    continue
                row = conn.execute(
                    "INSERT INTO data_fix_log (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                    (datetime.now(timezone.utc).isoformat(), rec["table_name"], rec["scope"], 1, rec["fix_rule"], rec["old_value_summary"], rec["new_value_summary"], rec["source"], rec["run_id"]),
                ).fetchone()
                inserted_ids.append(int(row[0]))
                inserted_records.append(rec)
            readback = [tuple(x) for x in conn.execute("SELECT id,run_id,scope,row_count,source FROM data_fix_log WHERE id = ANY(%s) ORDER BY id", (inserted_ids,)).fetchall()] if inserted_ids else []
            expected = {(rec["run_id"], rec["scope"], rec["source"]) for rec in inserted_records}
            actual_readback = {(rb[1], rb[2], rb[4]) for rb in readback}
            mismatch = len(readback) != len(inserted_ids) or any(rb[3] != 1 for rb in readback) or actual_readback != expected
            if mismatch:
                conn.rollback()
                raise RuntimeError(f"batch_readback_mismatch start={start} inserted={len(inserted_ids)} readback={len(readback)}")
            conn.commit()
            batches.append({"batch_start": start, "batch_size": len(batch), "inserted": len(inserted_ids), "skipped": len(batch) - len(inserted_ids), "readback_rows": len(readback), "readback_pass": True})
        after_log = tuple(conn.execute("SELECT count(*),max(id) FROM data_fix_log").fetchone())
        ledger_after = ledger_snapshot(conn)
        inserted_total = sum(x["inserted"] for x in batches)
        skipped_total = sum(x["skipped"] for x in batches)
        if ledger_before != ledger_after:
            raise RuntimeError("ledger_changed")
        result = {
            "run_id": "fixlog_backfill_applied_20261106",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "approval_ref": BACKFILL_APPROVAL,
            "db_writes": inserted_total,
            "ledger_writes": 0,
            "input_sha256": actual,
            "before_data_fix_log": {"row_count": before_log[0], "max_id": before_log[1]},
            "after_data_fix_log": {"row_count": after_log[0], "max_id": after_log[1]},
            "counts": {"candidate_records": len(records), "inserted": inserted_total, "skipped_existing": skipped_total, "sum": inserted_total + skipped_total},
            "batches": batches,
            "ledger_unchanged": {"pass": True, "before": ledger_before, "after": ledger_after},
            "parent_fix_log_id": {"D&A_revert_v6": 65884, "method": "source contains parent=65884; aggregate row untouched"},
        }
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({"status": "APPLIED", "inserted": inserted_total, "skipped": skipped_total, "data_fix_log_delta": after_log[0] - before_log[0], "ledger_unchanged": True}, ensure_ascii=False))
    finally:
        try:
            release_global_write_lock(conn)
        except Exception:
            pass
        conn.close()


if __name__ == "__main__":
    main()
