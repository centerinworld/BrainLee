#!/usr/bin/env python3
"""Fetch C1 capital-reduction/merger major reports into raw storage only."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from api_rate_limiter import api_limiter
from config import DART_API_KEY, DART_API_KEY2, DART_API_KEY3, DART_API_KEY4
from dart_key_manager import RotatingOpenDartReader

INPUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3d_20261107.json"
OUT = ROOT / "research_outputs/major_reports_c1_fetched_20261107.json"
RAW = ROOT.parent / "data_raw/dart_major_reports"
CALLER = "fetch_major_reports_c1_20261107"
ENDPOINTS = {"capital_reduction": "crDecsn", "stock_merge_or_reduction": "cmpMgDecsn", "reverse_split": "cmpMgDecsn", "share_reduction_unclassified": "cmpMgDecsn"}

def _rows() -> list[dict]:
    d = json.loads(INPUT.read_text(encoding="utf-8"))
    rows = [x["source_row"] for x in d.get("raw_reports", [])]
    rows += [x for x in d.get("holds", []) if x.get("hold_reason") != "no_report_in_window" or True]
    unique = {(str(x.get("stock_code")).zfill(6), str(x.get("event_date"))[:10], x.get("event_type")): x for x in rows}
    return list(unique.values())

def _corp_map() -> dict[str, str]:
    reader = RotatingOpenDartReader(quota_keys=["KEY1", "KEY2", "KEY3", "KEY4"])
    return {str(a).zfill(6): str(b) for a, b in zip(reader.corp_codes.stock_code, reader.corp_codes.corp_code) if str(a) not in {"nan", "None"}}

def _request(code: str, corp: str, event_date: str, endpoint: str, idx: int, keys: list[str]) -> dict:
    d = date.fromisoformat(event_date)
    params = {"crtfc_key": keys[idx % len(keys)], "corp_code": corp, "bgn_de": (d - timedelta(days=90)).strftime("%Y%m%d"), "end_de": (d + timedelta(days=30)).strftime("%Y%m%d")}
    allowed = api_limiter.wait("DART", quota_key=f"KEY{idx % len(keys) + 1}", caller=CALLER)
    safe = {**params, "crtfc_key": "***MASKED***"}
    if not allowed:
        return {"status": "LIMITER_BLOCKED", "message": "api_limiter returned false", "http_status": None, "url": f"https://opendart.fss.or.kr/api/{endpoint}.json", "params": safe, "list": []}
    try:
        resp = requests.get(f"https://opendart.fss.or.kr/api/{endpoint}.json", params=params, timeout=30)
        body = resp.json()
        return {"status": body.get("status"), "message": body.get("message"), "http_status": resp.status_code, "url": f"https://opendart.fss.or.kr/api/{endpoint}.json", "params": safe, "list": body.get("list", [])}
    except Exception as exc:
        return {"status": "ERROR", "message": type(exc).__name__, "http_status": None, "url": f"https://opendart.fss.or.kr/api/{endpoint}.json", "params": safe, "list": []}

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", action="store_true", help="skip already persisted raw files and prior output rows")
    args = parser.parse_args()
    rows = _rows(); keys = [x for x in (DART_API_KEY, DART_API_KEY2, DART_API_KEY3, DART_API_KEY4) if x]
    if not keys:
        raise SystemExit("no DART key configured")
    cmap = _corp_map(); RAW.mkdir(parents=True, exist_ok=True)
    prior = {}
    if args.resume and OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8"))
        for item in old.get("results", []):
            row = item.get("row", {})
            prior[(str(row.get("stock_code")).zfill(6), str(row.get("event_date"))[:10], row.get("event_type"))] = item
    results, saved_paths = [], []
    counts = {"success": 0, "013": 0, "out_of_range": 0, "error": 0}
    for i, row in enumerate(rows):
        code = str(row.get("stock_code")).zfill(6); event = str(row.get("event_date"))[:10]; endpoint = ENDPOINTS.get(row.get("event_type"), "crDecsn")
        row_key = (code, event, row.get("event_type"))
        if args.resume and row_key in prior and prior[row_key].get("status") in {"SAVED", "ALREADY_EXISTS", "013", "OUT_OF_RANGE"}:
            item = prior[row_key]
            results.append(item)
            if item.get("raw_path"):
                saved_paths.append(item["raw_path"])
            continue
        corp = cmap.get(code)
        if not corp:
            counts["error"] += 1; results.append({"row": row, "status": "ERROR", "reason": "corp_code_missing"}); continue
        p = RAW / f"{code}_{event}_{endpoint}.json"
        if p.exists():
            counts["success"] += 1; saved_paths.append(str(p)); results.append({"row": row, "status": "ALREADY_EXISTS", "raw_path": str(p)}); continue
        item = _request(code, corp, event, endpoint, i, keys)
        lst = item.pop("list", [])
        if lst:
            p.write_text(json.dumps({**item, "list": lst}, ensure_ascii=False, indent=2), encoding="utf-8")
            counts["success"] += 1; saved_paths.append(str(p)); results.append({"row": row, "status": "SAVED", "raw_path": str(p), "records": len(lst)})
        elif item["status"] == "013":
            counts["013"] += 1; results.append({"row": row, "status": "013", "response": item})
        elif str(row.get("event_date", ""))[:4] < "2015":
            counts["out_of_range"] += 1; results.append({"row": row, "status": "OUT_OF_RANGE", "response": item})
        else:
            counts["error"] += 1; results.append({"row": row, "status": "ERROR", "response": item})
        if i % 5 == 0:
            checkpoint = {"run_id": CALLER, "read_only": True, "db_writes": 0, "caller": CALLER, "input_rows": len(rows), "counts": counts, "saved_path_count": len(saved_paths), "saved_paths": sorted(set(saved_paths)), "results": results, "checkpoint_index": i}
            OUT.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    output = {"run_id": CALLER, "read_only": True, "db_writes": 0, "input": str(INPUT), "input_rows": len(rows), "caller": CALLER, "window": "event_date-90d through event_date+30d", "counts": counts, "saved_path_count": len(saved_paths), "saved_paths": sorted(set(saved_paths)), "results": results, "001260_2012": next((x for x in results if x["row"].get("stock_code") == "001260" and str(x["row"].get("event_date", "")).startswith("2012")), None), "input_sha256": hashlib.sha256(INPUT.read_bytes()).hexdigest(), "generated_at": datetime.now(timezone.utc).isoformat()}
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUT), "input_rows": len(rows), "counts": counts, "db_writes": 0}, ensure_ascii=False))

if __name__ == "__main__":
    main()
