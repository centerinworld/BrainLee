#!/usr/bin/env python3
"""Read-only DART periodic-report document fallback for CapEx raw-missing cells."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import sys
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
RAW = ROOT.parent / "data_raw" / "dart_major_reports" / "session1_capex_doc_20261109"
INVENTORY = ROOT / "research_outputs/session1_capex_raw_inventory_20261109.json"
CORP = ROOT / "data_cache/dart_corp_codes.json"
LIST_URL = "https://opendart.fss.or.kr/api/list.json"
DOC_URL = "https://opendart.fss.or.kr/api/document.xml"
REPORT_MONTH = {0: "12", 1: "03", 2: "06", 3: "09", 4: "12"}
REPRT = {0: "11011", 1: "11013", 2: "11012", 3: "11014", 4: "11011"}
KEY_NAMES = ("DART_API_KEY", "DART_API_KEY2", "DART_API_KEY3", "DART_API_KEY4")
CAPEX_TERMS = ("유형자산의 취득", "건설중인자산", "토지", "건물", "기계장치", "차량운반구", "비품", "시설장치")


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp949", errors="ignore")


def _number(text: str):
    text = text.replace(",", "").replace(" ", "").strip()
    if not text or text in ("-", "–", "—"):
        return None
    neg = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    try:
        value = float(text)
        return -value if neg else value
    except ValueError:
        return None


def _unit_multiplier(text: str):
    if "백만원" in text:
        return 1_000_000, "백만원"
    if "천원" in text:
        return 1_000, "천원"
    if "억원" in text:
        return 100_000_000, "억원"
    return 1, "원"


def extract_cashflow_rows(raw_text: str) -> dict:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw_text, "html.parser")
    plain = " ".join(soup.stripped_strings)
    multiplier, unit = _unit_multiplier(plain[:20000])
    rows = []
    for tr in soup.find_all("tr"):
        cells = [" ".join(c.stripped_strings) for c in tr.find_all(["td", "th"])]
        row_text = " | ".join(cells)
        if not row_text or not any(term in row_text for term in CAPEX_TERMS):
            continue
        numbers = [_number(x) for x in re.findall(r"(?:\(?-?\d[\d,]*\.?\d*\)?|[-–—])", row_text)]
        rows.append({"account_nm": cells[0] if cells else row_text, "text": row_text, "numbers": numbers[:8], "unit": unit, "multiplier": multiplier})
    return {"statement_found": "현금흐름표" in plain, "unit": unit, "multiplier": multiplier, "rows": rows, "text_excerpt": plain[:1200]}


def extract_zip(path: Path) -> dict:
    with zipfile.ZipFile(path) as zf:
        texts = [_decode(zf.read(n)) for n in zf.namelist() if n.lower().endswith((".xml", ".html", ".htm"))]
    return extract_cashflow_rows("\n".join(texts))


def report_matches(item, report_nm):
    y, q = int(item["year"]), int(item["quarter"])
    return str(y) in report_nm and REPORT_MONTH.get(q, "") in report_nm and ("사업보고서" in report_nm or "분기보고서" in report_nm or "반기보고서" in report_nm)


def build_items(limit: int | None):
    inv = json.loads(INVENTORY.read_text())
    rows = [x for x in inv["files"] if x["status"] == "NO_DATA_013"]
    rows = rows[:limit] if limit else rows
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    import config
    from api_rate_limiter import api_limiter
    import requests

    keys = [(n, getattr(config, n)) for n in KEY_NAMES if getattr(config, n, None)]
    corp = json.loads(CORP.read_text())
    items = build_items(args.sample or None)
    if args.start or args.count:
        items = items[args.start: args.start + args.count if args.count else None]
    before = api_limiter.status().get("DART", {})
    RAW.mkdir(parents=True, exist_ok=True)
    results = []
    for index, item in enumerate(items):
        print(f"{index + 1}/{len(items)} {item['stock_code']} {item['year']}Q{item['quarter']} {item['report_type']}", flush=True)
        code, year, q, fs = item["stock_code"], int(item["year"]), int(item["quarter"]), item["report_type"]
        key_name, key = keys[index % len(keys)]
        list_end_year = year + 1 if q == 0 else year
        listed = api_limiter.get("DART", LIST_URL, params={"crtfc_key": key, "corp_code": corp.get(code), "bgn_de": f"{year}0101", "end_de": f"{list_end_year}1231", "pblntf_ty": "A", "page_no": "1", "page_count": "100"}, timeout=30, caller="session1_capex_doc_list_20261109", quota_key=key_name)
        calls = 1
        payload = listed.json() if listed is not None else {}
        reports = [x for x in payload.get("list", []) if report_matches({"year": year, "quarter": q}, str(x.get("report_nm", "")))]
        if not reports:
            results.append({**item, "status": "NO_DATA", "list_status": payload.get("status"), "document_calls": 0, "report_candidates": []})
            continue
        report = sorted(reports, key=lambda x: (str(x.get("rcept_dt", "")), str(x.get("rcept_no", ""))), reverse=True)[0]
        rcept = str(report.get("rcept_no")); target = RAW / f"{code}_{year}_{q}_{fs}_{rcept}.zip"
        if target.exists():
            try:
                extraction = extract_zip(target)
                extraction_error = None
            except Exception as exc:
                extraction, extraction_error = {}, type(exc).__name__
            results.append({**item, "status": "ALREADY_EXISTS", "rcept_no": rcept, "raw_path": str(target), "report_nm": report.get("report_nm"), "document_calls": 0, "extraction": extraction, "extraction_error": extraction_error})
            continue
        doc = api_limiter.get("DART", DOC_URL, params={"crtfc_key": key, "rcept_no": rcept}, timeout=30, caller="session1_capex_doc_fetch_20261109", quota_key=key_name); calls += 1
        if doc is None or doc.status_code != 200:
            results.append({**item, "status": "ERROR", "rcept_no": rcept, "http_status": getattr(doc, "status_code", None), "document_calls": 1}); continue
        target.write_bytes(doc.content)
        try:
            extracted = extract_zip(target)
            extraction_error = None
        except Exception as exc:
            extracted, extraction_error = {}, type(exc).__name__
        results.append({**item, "status": "SAVED", "rcept_no": rcept, "report_nm": report.get("report_nm"), "raw_path": str(target), "raw_sha256": hashlib.sha256(doc.content).hexdigest(), "document_calls": 1, "extraction": extracted, "extraction_error": extraction_error, "db_writes": 0})
    after = api_limiter.status().get("DART", {})
    counts = Counter(x["status"] for x in results)
    out = {"read_only": True, "db_writes": 0, "generated_at": datetime.now(timezone.utc).isoformat(), "sample": bool(args.sample), "input_count": len(items), "counts": dict(counts), "limiter_before": before, "limiter_after": after, "results": results}
    Path(args.output).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output": args.output, "input_count": len(items), "counts": dict(counts), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
