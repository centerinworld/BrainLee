#!/usr/bin/env python3
"""Fetch only the approved high-priority DART raw queue.

This job deliberately writes raw files and a resumable JSONL audit only; it does
not touch financial_data, cash_flow_data, or any derived table.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
from api_rate_limiter import api_limiter  # noqa: E402

RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
QUEUE = ROOT / "research_outputs/dart_fetch_queue_isbs_20261107.json"
CAPEX_QUEUE = ROOT / "research_outputs/dart_fetch_queue_capex_20261108.json"
CAPEX = [ROOT / "research_outputs/sessionB_capex_v21_20261106.json",
         ROOT / "research_outputs/sessionB_capex_v22_20261106.json"]
OUT = ROOT / "research_outputs/dart_priority_fetch_20261107.jsonl"
REPRT = {1: "11013", 2: "11012", 3: "11014", 0: "11011", 4: "11011"}
KEY_NAMES = ("DART_API_KEY", "DART_API_KEY3", "DART_API_KEY4", "DART_API_KEY2")


def _item(x: dict) -> dict:
    return {"stock_code": str(x["stock_code"]), "year": int(x["year"]),
            "quarter": int(x["quarter"]), "report_type": str(x.get("report_type") or x.get("fs") or "CFS"),
            "reason": x.get("reason", "priority")}


def load_priority_items(queue_path: Path = QUEUE, capex_paths=CAPEX,
                        capex_queue_paths=None) -> list[dict]:
    """Queue files first, then unique raw-missing CapEx cells."""
    # Explicit first-day review item from the 1-18 handoff.  The latest
    # cash-flow period is used; an existing raw file is safely reported as
    # ALREADY_EXISTS rather than overwritten.
    items = [{"stock_code": "104830", "year": 2026, "quarter": 2,
              "report_type": "CFS", "reason": "manual_cash_flow_first_day"}]
    if queue_path.exists():
        data = json.loads(queue_path.read_text())
        items.extend(_item(x) for x in data.get("rows", []))
    for path in (capex_queue_paths if capex_queue_paths is not None else [CAPEX_QUEUE]):
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        items.extend(_item(x) for x in data.get("queue", data.get("rows", [])))
    for path in capex_paths:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        for key in ("all_cells", "candidates", "exceptions"):
            for x in data.get(key, []):
                marker = str(x.get("classification", "")) + " " + str(x.get("reason", ""))
                if "dart_raw_missing" in marker.lower() or "raw_file_missing" in marker.lower():
                    items.append({**x, "reason": "sessionB_capex_raw_missing"})
    seen = set()
    out = []
    for x in items:
        y = _item(x)
        key = (y["stock_code"], y["year"], y["quarter"], y["report_type"])
        if key not in seen:
            seen.add(key); out.append(y)
    # 2026-11-07: the first nightly batch must start with the explicitly
    # requested 104830 cash-flow raw files; preserve relative order otherwise.
    out.sort(key=lambda item: 0 if item["stock_code"] == "104830" else 1)
    return out


def caller_name() -> str:
    return "fetch_dart_priority_queue_20261107"


def _corp_map() -> dict:
    return json.loads((ROOT / "data_cache/dart_corp_codes.json").read_text())


def _key_values() -> list[tuple[str, str]]:
    return [(name, getattr(config, name, None)) for name in KEY_NAMES if getattr(config, name, None)]


def fetch_one(item: dict, corp_map: dict, key_name: str, api_key: str) -> dict:
    import requests
    code, year, quarter, fs = item["stock_code"], item["year"], item["quarter"], item["report_type"]
    corp = corp_map.get(code)
    result = {**item, "key_name": key_name, "raw_only": True, "db_writes": 0}
    if not corp:
        result.update(status="NO_CORP_CODE")
        return result
    params = {"crtfc_key": api_key, "corp_code": corp, "bsns_year": str(year),
              "reprt_code": REPRT[quarter], "fs_div": fs}
    resp = api_limiter.get("DART", "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                           params=params, timeout=25, caller=caller_name(), quota_key=key_name)
    if resp is None:
        result.update(status="RATE_LIMIT_OR_NETWORK")
        return result
    try:
        payload = resp.json()
    except Exception:
        result.update(status="INVALID_JSON", http_status=resp.status_code)
        return result
    status = str(payload.get("status"))
    result["http_status"] = resp.status_code
    result["dart_status"] = status
    rows = payload.get("list") or []
    if status != "000" or not rows:
        result["status"] = "NO_DATA_013" if status == "013" else "DART_ERROR"
        return result
    path = RAW_ROOT / code / f"{year}_{quarter}_{fs}.json.gz"
    if path.exists():
        result.update(status="ALREADY_EXISTS", raw_path=str(path))
        return result
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(rows, ensure_ascii=False).encode()
    path.write_bytes(gzip.compress(blob))
    result.update(status="SAVED", raw_path=str(path), sha256=hashlib.sha256(blob).hexdigest(), row_count=len(rows))
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-only", action="store_true")
    args = ap.parse_args()
    items = load_priority_items()
    if args.plan_only:
        print(json.dumps({"priority_count": len(items), "first": items[:5], "db_writes": 0}, ensure_ascii=False))
        return 0
    keys = _key_values()
    corp = _corp_map()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a", encoding="utf-8") as fh:
        for index, item in enumerate(items):
            if not keys:
                rec = {**item, "status": "NO_DART_KEY", "db_writes": 0}
            else:
                key_name, api_key = keys[index % len(keys)]
                rec = fetch_one(item, corp, key_name, api_key)
            rec["run_at"] = datetime.now(timezone.utc).isoformat()
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
    print(json.dumps({"priority_count": len(items), "output": str(OUT), "db_writes": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
