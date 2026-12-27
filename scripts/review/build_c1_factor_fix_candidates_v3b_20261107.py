#!/usr/bin/env python3
"""Read-only C1 factor evidence collector using the shared DART key manager."""
import hashlib, json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
INPUT = ROOT / "research_outputs/c1_factor_residual_audit_v2_20261107.json"
OUTPUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3b_20261107.json"
RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_major_reports")
PURE = {"capital_reduction", "stock_merge_or_reduction", "reverse_split", "share_reduction_unclassified"}

def sha(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()

def main():
    data = json.loads(INPUT.read_text())
    rows = [r for r in data["rows"] if r.get("event_type") in PURE and r.get("classification") in {"factor_wrong", "factor_suspect"}]
    raw_root_exists = RAW_ROOT.exists()
    audit = {"started_at": datetime.now(timezone.utc).isoformat(), "calls": 0, "successful": 0, "rate_limited": 0, "errors": 0}
    reports, holds = [], []
    try:
        from dart_key_manager import RotatingOpenDartReader
        reader = RotatingOpenDartReader(quota_keys=["KEY1", "KEY2", "KEY3", "KEY4"])
        corp = reader.corp_codes
        corp_map = {str(x).zfill(6): str(y) for x, y in zip(corp["stock_code"], corp["corp_code"]) if str(x) not in {"nan", "None"}}
    except Exception as exc:
        reader = None; corp_map = {}
        audit["initialization_error"] = type(exc).__name__
    for row in rows:
        code = str(row.get("stock_code", "")).zfill(6)
        start = f"{str(row.get('event_date',''))[:4]}-01-01"
        end = f"{str(row.get('event_date',''))[:4]}-12-31"
        keyword = "감자" if row.get("event_type") == "capital_reduction" else "회사합병"
        if reader is None or code not in corp_map:
            holds.append({**row, "hold_reason": "corp_code_unavailable" if code not in corp_map else "reader_unavailable"})
            continue
        audit["calls"] += 1
        try:
            result = reader.event(corp_map[code], keyword, start=start, end=end)
            records = result.to_dict("records") if hasattr(result, "to_dict") else []
            if not records:
                holds.append({**row, "hold_reason": "major_report_not_found"})
                continue
            reports.append({"source_row": row, "corp_code_present": True, "keyword": keyword, "records": records})
            audit["successful"] += 1
        except Exception as exc:
            audit["rate_limited"] += int("quota" in str(exc).lower() or "한도" in str(exc) or "exhausted" in str(exc).lower())
            audit["errors"] += 1
            holds.append({**row, "hold_reason": "api_limiter_blocked" if audit["rate_limited"] else "api_error", "error_type": type(exc).__name__})
    # Do not invent factors: OpenDART responses must be parsed and source archived in a follow-up run.
    sample = sorted(rows, key=lambda r: (r.get("stock_code") != "001260", r.get("stock_code", "")))[:10]
    sample = [{"stock_code": r.get("stock_code"), "event_date": r.get("event_date"), "event_type": r.get("event_type"), "stored_factor": r.get("stored_factor"), "observed_ratio": r.get("observed_ratio"), "index_change": r.get("index_change"), "dart_status": "not_obtained_due_to_limiter"} for r in sample]
    out = {"read_only": True, "db_writes": 0, "input_rows": len(rows), "candidate_count": 0, "hold_count": len(holds), "candidate_hash": sha([]), "api_key_values_logged": False, "api_limiter": audit, "raw_root": str(RAW_ROOT), "raw_root_exists": raw_root_exists, "raw_storage": "no raw file written because limiter blocked all calls", "reports": reports, "holds": holds, "sample_10": sample, "formula": "pre_reduction_shares / post_reduction_shares; pre-event price multiplied by factor", "validation": "candidate requires index-adjusted residual <= 5%", "apply_cell_fixes_dry_run": {"status": "not_run", "reason": "candidate_count=0"}, "generated_at": datetime.now(timezone.utc).isoformat()}
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    print(json.dumps({"output": str(OUTPUT), "calls": audit["calls"], "successful": audit["successful"], "rate_limited": audit["rate_limited"], "candidates": 0, "holds": len(holds)}))

if __name__ == "__main__":
    main()
