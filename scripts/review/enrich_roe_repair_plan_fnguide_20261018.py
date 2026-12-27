#!/usr/bin/env python3
"""Enrich the ROE repair plan with FnGuide Snapshot ROE, read-only.

The source plan is not modified and PostgreSQL is never opened. The output is
an evidence file; it is not an apply plan until DART/CFS representative-row
checks have also passed.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from collectors.fnguide_financial_collector import fetch_fnguide_eps_bps  # noqa: E402


def fetch_naver_roe(stock_code: str, timeout: float = 8.0) -> dict[int, float]:
    """Read Naver's annual ROE row as a secondary, read-only check."""
    import requests

    headers = {"User-Agent": "Mozilla/5.0", "Referer": "http://companyinfo.stock.naver.com"}
    session = requests.Session()
    landing = session.get(
        f"http://companyinfo.stock.naver.com/v1/company/c1040001.aspx?cmp_cd={stock_code}",
        headers=headers, timeout=timeout,
    )
    match = re.search(r"encparam:\s*'(.*?)'", landing.text)
    if not match:
        return {}
    response = session.get(
        "http://companyinfo.stock.naver.com/v1/company/cF4002.aspx"
        f"?cmp_cd={stock_code}&frq=0&rpt=1&finGubun=MAIN&frqTyp=0&cn=&encparam={match.group(1)}",
        headers=headers, timeout=timeout,
    )
    payload = response.json()
    years = []
    for raw in (payload.get("YYMM") or [])[:6]:
        year = re.match(r"(20\d{2})/", str(raw))
        years.append(int(year.group(1)) if year else None)
    roe_row = next((row for row in payload.get("DATA", []) if str(row.get("ACC_NM", "")).strip() == "ROE"), None)
    if not roe_row:
        return {}
    result = {}
    for index, year in enumerate(years, start=1):
        value = roe_row.get(f"DATA{index}")
        if year is not None and value not in (None, ""):
            result[year] = float(value)
    return result


def _close(a: float | None, b: float | None) -> bool | None:
    if a is None or b is None:
        return None
    return abs(a - b) <= max(0.05, max(abs(a), abs(b), 1.0) * 0.005)


def _select_stock_codes(rows: list[dict[str, str]], offset: int, limit: int) -> list[str]:
    """Select a non-overlapping batch from the unique stock-code order."""
    codes = list(dict.fromkeys(
        row["stock_code"] for row in rows
        if row.get("status") == "candidate_external_verification_required"
    ))
    start = max(0, int(offset))
    stop = None if int(limit) <= 0 else start + int(limit)
    return codes[start:stop]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--offset", type=int, default=0, help="stock-code batch offset; use with --limit to resume")
    ap.add_argument("--no-naver-fallback", action="store_true", help="do not query Naver when FnGuide has no ROE")
    ap.add_argument("--naver-workers", type=int, default=8)
    ap.add_argument("--output-dir", default="research_outputs/valuation_reconciliation_20261018")
    args = ap.parse_args()
    plan_path = Path(args.plan)
    if not plan_path.is_absolute():
        plan_path = ROOT / plan_path
    with plan_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    candidates = [r for r in rows if r["status"] == "candidate_external_verification_required"]
    codes = _select_stock_codes(rows, args.offset, args.limit)
    fetched = {}
    fetch_errors = {}
    naver = {}
    naver_errors = {}
    for code in codes:
        try:
            fetched[code] = fetch_fnguide_eps_bps(code)
        except Exception as exc:  # keep the batch auditable when one source is unavailable
            fetched[code] = {}
            fetch_errors[code] = f"{type(exc).__name__}: {exc}"
    if not args.no_naver_fallback:
        secondary_codes = [code for code in codes if not fetched[code].get("roe")]
        with ThreadPoolExecutor(max_workers=max(1, min(args.naver_workers, 16))) as pool:
            futures = {pool.submit(fetch_naver_roe, code): code for code in secondary_codes}
            for future in as_completed(futures):
                code = futures[future]
                try:
                    naver[code] = future.result()
                except Exception as exc:
                    naver[code] = {}
                    naver_errors[code] = f"{type(exc).__name__}: {exc}"

    out_rows = []
    counts = {"rows": 0, "fnguide_match": 0, "fnguide_mismatch": 0, "naver_match": 0,
              "naver_mismatch": 0, "no_external": 0}
    selected = set(codes)
    for row in rows:
        if row["stock_code"] not in selected:
            continue
        fg = fetched.get(row["stock_code"], {}).get(int(row["year"]), {})
        fg_roe = fg.get("roe")
        nv_roe = naver.get(row["stock_code"], {}).get(int(row["year"]))
        calc = float(row["calculated_roe"]) if row["calculated_roe"] else None
        match = _close(calc, fg_roe)
        naver_match = _close(calc, nv_roe)
        if row["stock_code"] in fetch_errors:
            decision = "hold_fnguide_fetch_error"
            counts["no_external"] += 1
        elif match is True:
            decision = "confirmed_formula_matches_fnguide"
            counts["fnguide_match"] += 1
        elif match is False:
            decision = "hold_formula_differs_from_fnguide"
            counts["fnguide_mismatch"] += 1
        elif naver_match is True:
            decision = "confirmed_formula_matches_naver"
            counts["naver_match"] += 1
        elif naver_match is False:
            decision = "hold_formula_differs_from_naver"
            counts["naver_mismatch"] += 1
        else:
            decision = "hold_no_fnguide_roe"
            counts["no_external"] += 1
        enriched = dict(row)
        enriched.update({
            "fnguide_roe": fg_roe,
            "formula_matches_fnguide": match,
            "fnguide_fetch_error": fetch_errors.get(row["stock_code"]),
            "naver_roe": nv_roe,
            "formula_matches_naver": naver_match,
            "naver_fetch_error": naver_errors.get(row["stock_code"]),
            "secondary_source_status": "naver_checked" if not args.no_naver_fallback else "naver_disabled",
            "decision": decision,
        })
        out_rows.append(enriched)
        counts["rows"] += 1

    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    # Keep batch artifacts unique even when a mocked/cache-backed batch finishes
    # within the same second as another batch.
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    out_csv = out_dir / f"roe_repair_plan_fnguide_{ts}.csv"
    out_json = out_dir / f"roe_repair_plan_fnguide_{ts}.json"
    fields = list(out_rows[0]) if out_rows else list(rows[0]) + ["fnguide_roe", "formula_matches_fnguide", "fnguide_fetch_error", "decision"]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(out_rows)
    payload = {"read_only": True, "source_plan": str(plan_path), "candidate_rows_total": len(candidates), "candidate_stock_codes_total": len(dict.fromkeys(r["stock_code"] for r in candidates)), "stock_offset": args.offset, "stocks_requested": len(codes), "counts": counts, "output_csv": str(out_csv)}
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
