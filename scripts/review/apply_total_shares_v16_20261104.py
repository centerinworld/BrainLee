#!/usr/bin/env python3
"""Apply the approved total_shares NULL-fill candidate artifact only."""
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review.fixlog_concurrency import acquire_global_write_lock, release_global_write_lock
from scripts.review._wpaudit_guard import require_approval
from write_protection import safe_update

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "research_outputs/session1_total_shares_v16_20261104.json"
APPROVAL = "total_shares_fill_20261104_v16"
RUN_ID = "apply_total_shares_v16_20261104"
BACKUP = "financial_data_backup_total_shares_v16_20261104"
OUT = ROOT / "logs/apply_total_shares_v16_20261104.json"
BATCH = 1000

def sha256(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def row_hash(ids):
    return hashlib.sha256(",".join(str(x) for x in sorted(int(i) for i in ids)).encode()).hexdigest()

def load_plan():
    if sha256(INPUT) != "5f489d883e5eceef1fa1631e3a81b6452337fb6e65f8f18ddecb952eb3d41607":
        raise RuntimeError("input_sha256_drift")
    d = json.loads(INPUT.read_text())
    if d.get("approval_ref") != APPROVAL or d.get("candidate_row_id_sha256") != "a6ffae65305eccf219dbf2422c93a217637bcb548200e45e564f1613ecafdc45":
        raise RuntimeError("approval_or_candidate_hash_drift")
    c = d.get("candidate_cells", [])
    if len(c) != 86558 or any(x.get("op") != "null_fill" or x.get("before") is not None for x in c):
        raise RuntimeError("candidate_contract_drift")
    return d, c

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--apply", action="store_true"); ap.add_argument("--approval-ref"); args = ap.parse_args(); approval_ref = require_approval(args.apply, args.approval_ref)
    plan, candidates = load_plan()
    mode = "apply" if args.apply else "dry-run"
    conn = connect_primary_db(timeout=900, readonly=not args.apply)
    result = {"run_id": RUN_ID, "generated_at": datetime.now(timezone.utc).isoformat(),
              "input_sha256": sha256(INPUT), "db_writes": 0, "read_only": not args.apply,
              "approval_ref": APPROVAL, "backup_table": BACKUP,
              "readback_plan": "1,000행 배치별 전체 대상 readback; 불일치 시 backup 복원 후 중단",
              "mode": mode}
    try:
        if args.apply:
            acquire_global_write_lock(conn)
        ids = [int(x["financial_id"]) for x in candidates]
        if row_hash(ids) != plan["candidate_row_id_sha256"]: raise RuntimeError("candidate_row_id_hash_drift")
        actual = conn.execute("SELECT id,total_shares FROM financial_data WHERE id = ANY(%s) ORDER BY id", (ids,)).fetchall()
        byid = {int(r[0]): r[1] for r in actual}
        drift = [x["financial_id"] for x in candidates if x["financial_id"] not in byid or byid[x["financial_id"]] is not None]
        if drift: raise RuntimeError(f"before_gate_drift={len(drift)}")
        result.update({"candidate_cells": len(candidates), "before_recheck": {"rows": len(actual), "null_rows": len(actual)-len(drift), "drift": len(drift)}})
        if not args.apply:
            result["counts"] = {"null_fill":len(candidates), "assert_sum_counts": True}
            OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
            print(json.dumps(result, ensure_ascii=False)); return
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (BACKUP,))
        if conn.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s", (BACKUP,)).fetchone(): raise RuntimeError("backup_table_exists")
        conn.execute(f"CREATE TABLE {BACKUP} AS SELECT * FROM financial_data WHERE false")
        conn.execute(f"INSERT INTO {BACKUP} SELECT * FROM financial_data WHERE id = ANY(%s)", (ids,))
        backup_count = conn.execute(f"SELECT count(*) FROM {BACKUP}").fetchone()[0]
        if backup_count != len(candidates): raise RuntimeError(f"backup_count={backup_count}")
        for i in range(0, len(candidates), BATCH):
            batch = candidates[i:i+BATCH]
            for x in batch:
                result = safe_update(conn, "financial_data", int(x["financial_id"]), {"total_shares": x["after"]}, approval_ref=approval_ref, writer=__name__)
                if not result.get("updated"): raise RuntimeError(f"safe_update_rejected id={x['financial_id']}")
        conn.commit()
        mismatches=[]
        for i in range(0, len(candidates), BATCH):
            ids2=[x["financial_id"] for x in candidates[i:i+BATCH]]
            got=conn.execute("SELECT id,total_shares FROM financial_data WHERE id = ANY(%s)", (ids2,)).fetchall()
            g={int(a):b for a,b in got}
            mismatches += [x["financial_id"] for x in candidates[i:i+BATCH] if x["financial_id"] not in g or float(g[x["financial_id"]]) != float(x["after"])]
        if mismatches:
            conn.execute("BEGIN")
            conn.execute(f"UPDATE financial_data f SET total_shares=b.total_shares FROM {BACKUP} b WHERE f.id=b.id")
            conn.commit(); raise RuntimeError(f"readback_mismatch={len(mismatches)}; restored_from_backup={BACKUP}")
        conn.execute("INSERT INTO data_fix_log (fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (CURRENT_TIMESTAMP,%s,%s,%s,%s,%s,%s,%s,%s)", ("financial_data", "total_shares approved NULL-fill", len(candidates), "NULL-only field update; source=stock_price_daily.shares", json.dumps({"before":"NULL","backup_table":BACKUP}), json.dumps({"applied":len(candidates),"readback_mismatches":0}), "stock_price_daily.shares; approval_ref="+APPROVAL, RUN_ID))
        conn.commit()
        result.update({"db_writes":len(candidates), "readback": {"checked":len(candidates), "mismatches":0}, "backup_row_count":backup_count})
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
        print(json.dumps(result, ensure_ascii=False))
    finally:
        if args.apply:
            try:
                release_global_write_lock(conn)
            except Exception:
                pass
        conn.close()
if __name__ == "__main__": main()
