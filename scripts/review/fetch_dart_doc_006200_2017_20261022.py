#!/usr/bin/env python3
"""Fetch exactly one 006200 FY2017 business-report ZIP from OpenDART.

This script only writes the requested raw document and a small fetch manifest;
it does not write PostgreSQL or any financial ledger.
"""
from __future__ import annotations

import io
import json
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT.parent / "data_raw" / "dart_doc" / "006200"
MANIFEST = ROOT / "research_outputs" / "dart_doc_006200_2017_fetch_20261022.json"
CORP_CODE = "00159254"


def _keys() -> list[str]:
    result = []
    for name in ("DART_API_KEY", "DART_API_KEY2", "DART_API_KEY3", "DART_API_KEY4"):
        value = os.environ.get(name, "")
        if value:
            result.append(value)
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            for name in ("DART_API_KEY", "DART_API_KEY2", "DART_API_KEY3", "DART_API_KEY4"):
                if line.startswith(name + "="):
                    value = line.split("=", 1)[1].strip()
                    if value:
                        result.append(value)
    return list(dict.fromkeys(result))


def _get(url: str, params: dict, *, timeout: int = 45):
    keys = _keys()
    if not keys:
        raise RuntimeError("DART API key is not configured")
    last = None
    for key in keys:
        query = dict(params, crtfc_key=key)
        response = requests.get(url, params=query, timeout=timeout)
        last = response
        if response.status_code != 200:
            continue
        if url.endswith("list.json"):
            payload = response.json()
            if payload.get("status") == "020":
                continue
            return payload
        if response.content[:2] == b"PK":
            return response
        try:
            payload = response.json()
        except Exception:
            payload = {}
        if payload.get("status") == "020":
            continue
        raise RuntimeError(f"document API did not return ZIP: {payload}")
    raise RuntimeError(f"DART request failed: {getattr(last, 'status_code', None)}")


def main() -> None:
    listing = _get("https://opendart.fss.or.kr/api/list.json", {
        "corp_code": CORP_CODE, "bgn_de": "20180101", "end_de": "20181231",
        "pblntf_ty": "A", "page_no": "1", "page_count": "100",
    })
    candidates = [
        item for item in listing.get("list", [])
        if "사업보고서" in item.get("report_nm", "")
        and "반기" not in item.get("report_nm", "")
        and "분기" not in item.get("report_nm", "")
        and "(2017." in item.get("report_nm", "")
    ]
    if not candidates:
        raise RuntimeError("FY2017 사업보고서가 목록에 없습니다")
    item = sorted(candidates, key=lambda x: (x.get("rcept_dt", ""), x.get("rcept_no", "")))[-1]
    response = _get("https://opendart.fss.or.kr/api/document.xml", {"rcept_no": item["rcept_no"]})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / f"2017_{item['rcept_no']}.zip"
    target.write_bytes(response.content)
    with zipfile.ZipFile(io.BytesIO(response.content)):
        pass
    manifest = {
        "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "read_only_ledger": True,
        "db_writes": 0,
        "corp_code": CORP_CODE,
        "stock_code": "006200",
        "fiscal_year": 2017,
        "report": item,
        "path": str(target.relative_to(ROOT.parent)),
        "candidate_count": len(candidates),
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False))


if __name__ == "__main__":
    main()
