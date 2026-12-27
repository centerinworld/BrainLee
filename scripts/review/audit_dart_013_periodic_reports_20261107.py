#!/usr/bin/env python3
"""Separate DART 013 (no filing) from periodic-report/XBRL absence.

Raw-only: no PostgreSQL connection and no ledger writes.  The list endpoint is
called once per 013 record; document.xml is fetched only when a matching
periodic report is found.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import config  # noqa: E402
from api_rate_limiter import api_limiter  # noqa: E402

INP = ROOT / "research_outputs/fetch_consolidated_dart_raw_20261107.jsonl"
OUT = ROOT / "research_outputs/dart_013_periodic_audit_20261107_v3.jsonl"
RAW_DOC = ROOT.parent / "data_raw" / "dart_doc"
CALLER = "audit_dart_013_periodic_reports_20261107"
LIST_URL = "https://opendart.fss.or.kr/api/list.json"
DOC_URL = "https://opendart.fss.or.kr/api/document.xml"
KEY_NAMES = ("DART_API_KEY", "DART_API_KEY3", "DART_API_KEY4", "DART_API_KEY2")
REPORT_CODES = {"0": "11011", "1": "11013", "2": "11012", "3": "11014"}


def keys():
    return [(n, getattr(config, n, None)) for n in KEY_NAMES if getattr(config, n, None)]


def corp_map():
    return json.loads((ROOT / "data_cache/dart_corp_codes.json").read_text())


def report_matches(name: str, year: int, report_code: str) -> bool:
    n = str(name or "")
    if str(year) not in n:
        return False
    if report_code == "0":
        return "사업보고서" in n and "분기" not in n and "반기" not in n
    if report_code == "2":
        return ("반기보고서" in n or "반기 보고서" in n) and ("06" in n or "반기" in n)
    if report_code == "1":
        return ("분기보고서" in n or "분기 보고서" in n) and ".03" in n
    return ("분기보고서" in n or "분기 보고서" in n) and ".09" in n


def get_json(endpoint, params, key_name, key_value):
    import requests
    resp = api_limiter.get("DART", endpoint, params={**params, "crtfc_key": key_value},
                           timeout=45, caller=CALLER, quota_key=key_name)
    if resp is None:
        return None, {"status": "LIMITER_OR_NETWORK", "http_status": None}
    try:
        data = resp.json()
    except Exception as exc:
        return None, {"status": "INVALID_JSON", "http_status": resp.status_code, "error": str(exc)[:300]}
    return data, {"status": str(data.get("status")), "http_status": resp.status_code,
                  "message": data.get("message")}


def fetch_doc(rcept_no, code, year, key_name, key_value):
    import requests
    resp = api_limiter.get("DART", DOC_URL, params={"crtfc_key": key_value, "rcept_no": rcept_no},
                           timeout=60, caller=CALLER, quota_key=key_name)
    if resp is None:
        return {"status": "LIMITER_OR_NETWORK"}
    if resp.status_code != 200 or resp.content[:2] != b"PK":
        return {"status": "DOCUMENT_ERROR", "http_status": resp.status_code,
                "prefix": resp.content[:120].decode("utf-8", "replace")}
    try:
        with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
            z.testzip()
    except Exception as exc:
        return {"status": "DOCUMENT_INVALID_ZIP", "error": str(exc)[:300]}
    path = RAW_DOC / code / f"{year}_{rcept_no}.zip"
    if path.exists():
        return {"status": "DOCUMENT_ALREADY_EXISTS", "raw_path": str(path)}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(resp.content)
    return {"status": "DOCUMENT_SAVED", "raw_path": str(path),
            "sha256": hashlib.sha256(resp.content).hexdigest(), "bytes": len(resp.content)}


def load_targets():
    meta = {}
    source = ROOT / "research_outputs/fetch_request_consolidated_20261107.json"
    if source.exists():
        for item in json.loads(source.read_text()).get("files", []):
            meta[(str(item["stock_code"]), int(item["year"]), str(item["report_code"]), str(item["report_type"]))] = item
    rows = []
    for line in INP.read_text().splitlines():
        r = json.loads(line)
        if r.get("status") == "NO_DATA_013":
            rows.append({**meta.get(tuple(r.get("key", [])), {}), **r})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    targets = load_targets(); cmap = corp_map(); ks = keys()
    done = set()
    if OUT.exists():
        for line in OUT.read_text().splitlines():
            try:
                old = json.loads(line)
                if old.get("classification") != "ERROR":
                    done.add(tuple(old["key"]))
            
            except Exception: pass
    with OUT.open("a", encoding="utf-8") as fh:
        processed = 0
        for t in targets:
            key = tuple(t["key"])
            if key in done: continue
            if args.limit and processed >= args.limit: break
            code, year, report_code, fs = key
            base = {"key": list(key), "stock_code": code, "year": int(year),
                    "report_code": report_code, "report_type": fs,
                    "fnltt": {"endpoint": t.get("endpoint"), "response_code": t.get("http_status"),
                              "dart_status": t.get("dart_status"), "queried_at": t.get("queried_at")},
                    "listed_date": None, "db_writes": 0, "raw_only": True}
            if not ks or not cmap.get(str(code)):
                base.update(classification="ERROR", error="NO_KEY_OR_CORP_CODE")
            else:
                name, value = ks[processed % len(ks)]
                params = {"corp_code": cmap[str(code)], "bgn_de": f"{int(year)-1}0101",
                          "end_de": f"{int(year)+2}1231", "pblntf_ty": "A",
                          "page_no": "1", "page_count": "100"}
                data, meta = get_json(LIST_URL, params, name, value)
                base["list_query"] = {"endpoint": LIST_URL, "response_code": meta.get("http_status"),
                                       "dart_status": meta.get("status"), "queried_at": datetime.now(timezone.utc).isoformat(),
                                       "bgn_de": params["bgn_de"], "end_de": params["end_de"], "pblntf_ty": "A"}
                hits = [x for x in (data or {}).get("list", []) if report_matches(x.get("report_nm"), int(year), str(report_code))]
                if not hits and meta.get("status") == "000":
                    base["listed_date"] = t.get("listed_date")
                    base.update(classification="DART_013_NO_FILING", other_report_type_absent=True,
                                evidence={"queried_at": base["list_query"]["queried_at"], "endpoint": f"{t.get('endpoint')} + {LIST_URL}",
                                          "response_code": {"fnltt": t.get("http_status"), "list": meta.get("http_status")},
                                          "other_report_type_absent": True, "listed_date": t.get("listed_date")})
                elif hits:
                    h = sorted(hits, key=lambda x: (x.get("rcept_dt", ""), x.get("rcept_no", "")))[-1]
                    base["listed_date"] = t.get("listed_date")
                    base.update(classification="XBRL_NOT_AVAILABLE", report={"rcept_no": h.get("rcept_no"),
                                "report_nm": h.get("report_nm"), "rcept_dt": h.get("rcept_dt"), "corp_name": h.get("corp_name")})
                    base["document"] = fetch_doc(h.get("rcept_no"), str(code), int(year), name, value)
                else:
                    base.update(classification="ERROR", error=f"LIST_{meta.get('status')}")
            base["run_at"] = datetime.now(timezone.utc).isoformat()
            fh.write(json.dumps(base, ensure_ascii=False) + "\n"); fh.flush()
            done.add(key); processed += 1
    print(json.dumps({"target_count": len(targets), "processed_this_run": processed,
                      "resumed": len(done)-processed, "output": str(OUT), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__": main()
