#!/usr/bin/env python3
"""Resumable, raw-only fetcher for the consolidated DART request list.

This script never opens the primary database.  It writes only missing
``data_raw/dart_fnltt`` files and a JSONL checkpoint/audit file.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
from api_rate_limiter import api_limiter  # noqa: E402

RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
INPUT = ROOT / "research_outputs/fetch_request_consolidated_20261107.json"
OUTPUT = ROOT / "research_outputs/fetch_consolidated_dart_raw_20261107.jsonl"
CALLER = "fetch_consolidated_dart_raw_20261107"
REPORT_CODES = {"0": "11011", "1": "11013", "2": "11012", "3": "11014"}
REPORT_CODE_TO_Q = {value: key for key, value in REPORT_CODES.items()}
KEY_NAMES = ("DART_API_KEY", "DART_API_KEY3", "DART_API_KEY4", "DART_API_KEY2")


def report_code_to_q(report_code: str) -> str:
    """Return the retained raw-reader quarter key for a DART report code."""
    try:
        value = str(report_code)
        return value if value in REPORT_CODES else REPORT_CODE_TO_Q[value]
    except KeyError as exc:
        raise ValueError(f"unsupported DART report code: {report_code}") from exc


def _keys():
    return [(n, getattr(config, n, None)) for n in KEY_NAMES if getattr(config, n, None)]


def _corp_map(path=None):
    return json.loads((path or (ROOT / "data_cache/dart_corp_codes.json")).read_text())


def _key(item):
    return (str(item["stock_code"]), int(item["year"]), str(item["report_code"]), str(item["report_type"]))


def load_items():
    data = json.loads(INPUT.read_text())
    missing = [x for x in data["files"] if not x.get("exists")]
    normal = [x for x in missing if not x.get("pre_listing_suspected")]
    pre = [x for x in missing if x.get("pre_listing_suspected")]
    # Normal missing files are first; pre-listing files are deliberately last
    # and retain their 013 evidence in the audit stream.
    out = []
    seen = set()
    for item in normal + pre:
        k = _key(item)
        if k not in seen:
            seen.add(k); out.append(item)
    return out, len(normal), len(pre)


def _fetch(item, corp, key_name, api_key, raw_root):
    import requests
    code = str(item["stock_code"])
    result = {"key": list(_key(item)), "stock_code": code,
              "year": int(item["year"]), "report_code": str(item["report_code"]),
              "report_type": str(item["report_type"]), "pre_listing_suspected": bool(item.get("pre_listing_suspected")),
              "raw_only": True, "db_writes": 0, "key_name": key_name,
              "endpoint": "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json"}
    corp_code = corp.get(code)
    if not corp_code:
        result.update(status="CORP_CODE_MISSING", http_status=None)
        return result
    report_code = str(item["report_code"])
    dart_report_code = REPORT_CODES.get(report_code, report_code)
    params = {"crtfc_key": api_key, "corp_code": corp_code, "bsns_year": str(item["year"]),
              "reprt_code": dart_report_code, "fs_div": str(item["report_type"])}
    try:
        resp = api_limiter.get("DART", result["endpoint"], params=params, timeout=30,
                               caller=CALLER, quota_key=key_name)
    except Exception as exc:
        result.update(status="ERROR", error_type=type(exc).__name__, error=str(exc)[:300])
        return result
    result["http_status"] = getattr(resp, "status_code", None) if resp is not None else None
    result["queried_at"] = datetime.now(timezone.utc).isoformat()
    if resp is None:
        result.update(status="LIMITER_OR_NETWORK")
        return result
    try:
        payload = resp.json()
    except Exception as exc:
        result.update(status="ERROR", error_type="INVALID_JSON", error=str(exc)[:300])
        return result
    dart_status = str(payload.get("status"))
    result.update(dart_status=dart_status, message=payload.get("message"), row_count=len(payload.get("list") or []))
    rows = payload.get("list") or []
    if dart_status == "013":
        result["status"] = "NO_DATA_013"
        return result
    if dart_status != "000" or not rows:
        result["status"] = "DART_ERROR" if dart_status != "000" else "EMPTY_SUCCESS"
        return result
    q = report_code_to_q(item["report_code"])
    path = raw_root / code / f"{item['year']}_{q}_{item['report_type']}.json.gz"
    result["raw_path"] = str(path)
    if path.exists():
        result["status"] = "ALREADY_EXISTS"
        return result
    blob = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(blob))
    result.update(status="SAVED", sha256=hashlib.sha256(blob).hexdigest(), saved_rows=len(rows))
    return result


def main():
    global INPUT, OUTPUT, RAW_ROOT
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--input", type=Path, default=INPUT)
    ap.add_argument("--output", type=Path, default=OUTPUT)
    ap.add_argument("--raw-root", type=Path, default=RAW_ROOT)
    ap.add_argument("--corp-map", type=Path, default=None)
    args = ap.parse_args()
    INPUT, OUTPUT, RAW_ROOT = args.input, args.output, args.raw_root
    items, normal_count, pre_count = load_items()
    def display_path(path):
        try:
            return str(path.relative_to(ROOT))
        except ValueError:
            return str(path)
    plan = {"total": len(items), "normal_first": normal_count, "pre_listing_last": pre_count,
            "input": display_path(INPUT), "output": display_path(OUTPUT), "db_writes": 0}
    if args.plan_only:
        print(json.dumps(plan, ensure_ascii=False)); return 0
    done = set()
    if OUTPUT.exists():
        for line in OUTPUT.read_text().splitlines():
            try:
                rec = json.loads(line); done.add(tuple(rec.get("key", [])))
            except Exception:
                continue
    keys = _keys(); corp = _corp_map(args.corp_map); count = 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("a", encoding="utf-8") as fh:
        for item in items:
            if _key(item) in done:
                continue
            if args.limit and count >= args.limit:
                break
            if not keys:
                rec = {"key": list(_key(item)), "status": "NO_DART_KEY", "db_writes": 0}
            else:
                name, value = keys[count % len(keys)]
                rec = _fetch(item, corp, name, value, RAW_ROOT)
            rec["run_at"] = datetime.now(timezone.utc).isoformat()
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); fh.flush()
            done.add(_key(item)); count += 1
    print(json.dumps({**plan, "processed_this_run": count, "resumed": len(done) - count}, ensure_ascii=False))


if __name__ == "__main__":
    main()
