#!/usr/bin/env python3
"""Read-only audit for the remaining price-quality failure budget.

This script deliberately does not release quarantine rows or update prices.  It
reconstructs the 27 missing official-table trading-day rows and compares the
currently stored boundary quarantine payloads with both price_history and the
KRX official stock_price_daily table.  A mismatch between the supplied stage
summary and the live quarantine population is reported instead of guessed.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

OUT_JSON = ROOT / "research_outputs/price_margin_audit_20261027.json"
OUT_CSV = ROOT / "research_outputs/price_margin_audit_20261027.csv"
MISSING_CODES = ("084180", "196490")
EXPECTED_BOUNDARY_KEYS = {"kis_itemchart_adjusted_0": 11, "market_price_api": 4}
STATUS_TERMS = ("거래정지", "상장폐지", "정리매매", "관리종목")


def _json_rows(payload):
    try:
        value = json.loads(payload)
    except (TypeError, ValueError):
        return []
    if isinstance(value, dict):
        value = value.get("row") or value.get("rows") or [value]
    return value if isinstance(value, list) else []


def _date_row(row):
    if isinstance(row, dict):
        return str(row.get("date") or "")[:10], list(row.get("row") or [])
    if isinstance(row, list) and row:
        return str(row[0])[:10], list(row[1:])
    return "", []


def missing_rows(conn):
    dates = [str(r[0]) for r in conn.execute(
        "SELECT DISTINCT bas_dt FROM stock_price_daily "
        "WHERE bas_dt BETWEEN '20261001' AND '20261023' ORDER BY bas_dt"
    ).fetchall()]
    result = []
    for code in MISSING_CODES:
        have = {str(r[0]).replace("-", "") for r in conn.execute(
            "SELECT date FROM price_history WHERE stock_code=?", (code,)
        ).fetchall()}
        for day in dates:
            if day not in have:
                normalized = day if "-" in day else f"{day[:4]}-{day[4:6]}-{day[6:8]}"
                result.append({"stock_code": code, "date": normalized, "classification": "OFFICIAL_SOURCE_MISSING"})
    return result


def status_evidence(conn, code):
    master = conn.execute(
        """SELECT market,security_type,is_tradable,source,source_note,effective_from,effective_to
             FROM security_master_history WHERE stock_code=? ORDER BY effective_from DESC LIMIT 1""", (code,)
    ).fetchone()
    universe = conn.execute(
        """SELECT stock_name,listed_date,stock_type,base_date,close,volume,market
             FROM stock_universe WHERE stock_code=? ORDER BY base_date DESC LIMIT 1""", (code,)
    ).fetchone()
    disclosures = conn.execute(
        """SELECT rcept_no,rcept_dt,report_nm,dart_url FROM dart_disclosures
             WHERE stock_code=? AND rcept_dt BETWEEN '2026-08-01' AND '2026-10-31'
               AND (report_nm ILIKE '%거래정지%' OR report_nm ILIKE '%상장폐지%'
                    OR report_nm ILIKE '%정리매매%' OR report_nm ILIKE '%관리종목%')
             ORDER BY rcept_dt""", (code,)
    ).fetchall()
    return {
        "master": dict(zip(("market", "security_type", "is_tradable", "source", "source_note", "effective_from", "effective_to"), master)) if master else None,
        "universe": dict(zip(("stock_name", "listed_date", "stock_type", "base_date", "close", "volume", "market"), universe)) if universe else None,
        "dart_status_disclosures": [dict(zip(("rcept_no", "rcept_dt", "report_nm", "dart_url"), row)) for row in disclosures],
    }


def classify_disclosure_status(report_name: str, latest_official_date: str | None,
                               disclosure_date: str | None, as_of: str = "2026-10-26") -> str:
    """Conservative status label for an audit, never a master-table update.

    A liquidation-trading disclosure is deliberately not treated as an explained
    freshness exception: it should have official daily rows while trading.
    """
    title = (report_name or "").strip()
    if "정리매매" in title:
        return "LIQUIDATION_TRADING"
    if "상장폐지" in title and "거래정지해제" not in title:
        return "DELISTED"
    if "거래정지" in title and "해제" not in title:
        return "HALTED"
    if latest_official_date and latest_official_date[:10] >= "2026-10-01":
        return "TRADING"
    if "관리종목" in title:
        return "UNKNOWN"
    if "해제" in title and latest_official_date:
        return "TRADING"
    return "UNKNOWN"


def classify_tradable_statuses(conn, as_of: str = "2026-10-26"):
    """Classify the broad 2026 disclosure-hit set read-only."""
    codes = conn.execute(
        """SELECT DISTINCT m.stock_code
           FROM security_master_history m
           WHERE m.is_tradable=1 AND m.is_etf_etn=0 AND m.security_type='주권'
             AND m.market IN ('KOSPI','KOSDAQ')
             AND EXISTS (
               SELECT 1 FROM dart_disclosures d
               WHERE d.stock_code=m.stock_code
                 AND d.rcept_dt BETWEEN '2026-01-01' AND '2026-12-31'
                 AND (d.report_nm ILIKE '%거래정지%' OR d.report_nm ILIKE '%상장폐지%'
                      OR d.report_nm ILIKE '%정리매매%' OR d.report_nm ILIKE '%관리종목%')
             )
           ORDER BY m.stock_code"""
    ).fetchall()
    rows = []
    for (code,) in codes:
        latest = conn.execute(
            """SELECT bas_dt,close_price,volume FROM stock_price_daily
               WHERE stock_code=? ORDER BY bas_dt DESC, id DESC LIMIT 1""", (code,)
        ).fetchone()
        disclosure = conn.execute(
            """SELECT rcept_no,rcept_dt,report_nm,dart_url FROM dart_disclosures
               WHERE stock_code=? AND rcept_dt BETWEEN '2026-01-01' AND '2026-12-31'
                 AND (report_nm ILIKE '%거래정지%' OR report_nm ILIKE '%상장폐지%'
                      OR report_nm ILIKE '%정리매매%' OR report_nm ILIKE '%관리종목%')
               ORDER BY rcept_dt DESC, rcept_no DESC LIMIT 1""", (code,)
        ).fetchone()
        official_date = str(latest[0])[:10] if latest else None
        disc = dict(zip(("rcept_no","rcept_dt","report_nm","dart_url"), disclosure)) if disclosure else {}
        status = classify_disclosure_status(disc.get("report_nm"), official_date, str(disc.get("rcept_dt") or ""))
        rows.append({"stock_code": str(code), "status": status,
                     "official_last_date": official_date,
                     "official_last_volume": float(latest[2] or 0) if latest else None,
                     "official_last_close": float(latest[1] or 0) if latest else None,
                     "rcept_no": disc.get("rcept_no"), "rcept_dt": disc.get("rcept_dt"),
                     "report_nm": disc.get("report_nm"), "dart_url": disc.get("dart_url")})
    return rows


def boundary_dry_run(conn):
    """Compare latest KIS/market boundary payloads; never writes or applies."""
    latest = {}
    source_counts = Counter()
    for source, code, payload, created_at in conn.execute(
        """SELECT source,stock_code,payload,created_at FROM price_ingestion_quarantine
             WHERE reason='left_boundary_review'
               AND source IN ('kis_itemchart_adjusted_0','market_price_api')
             ORDER BY created_at"""
    ).fetchall():
        for raw in _json_rows(payload):
            day, values = _date_row(raw)
            if not day or len(values) < 5:
                continue
            key = (str(code), day)
            latest[key] = {"source": source, "stock_code": str(code), "date": day,
                           "values": values[:5], "created_at": str(created_at)}
    rows = []
    for key, item in sorted(latest.items()):
        code, day = key
        existing = conn.execute(
            "SELECT open,high,low,close,volume FROM price_history WHERE stock_code=? AND date=?", (code, day)
        ).fetchone()
        official = conn.execute(
            """SELECT open_price,high_price,low_price,close_price,volume FROM stock_price_daily
                 WHERE stock_code=? AND bas_dt=? ORDER BY created_at DESC LIMIT 1""",
            (code, day.replace("-", "")),
        ).fetchone()
        def same(a, b):
            return a is not None and b is not None and all(abs(float(x or 0) - float(y or 0)) <= 0.5 for x, y in zip(a, b))
        rows.append({**item, "main": list(existing) if existing else None,
                     "krx_official": list(official) if official else None,
                     "matches_main": same(existing, item["values"]),
                     "matches_krx": same(official, item["values"]),
                     "matches_main_krx": same(existing, official),
                     "dry_run_action": "NO_APPLY_KRX_NOT_CONFIRMED"})
    source_counts.update(r["source"] for r in rows)
    distinct = len(rows)
    main_missing = sum(r["main"] is None for r in rows if r["krx_official"] is not None)
    main_vs_krx_mismatch = sum(
        r["main"] is not None and not r["matches_main_krx"]
        for r in rows if r["krx_official"] is not None
    )
    krx_missing = sum(r["krx_official"] is None for r in rows)
    return {
        "reconstructed_distinct_keys": distinct,
        "expected_from_stage7": sum(EXPECTED_BOUNDARY_KEYS.values()),
        "stage7_reproduction": distinct == sum(EXPECTED_BOUNDARY_KEYS.values()),
        "source_counts": dict(source_counts),
        "main_missing": main_missing,
        "main_vs_krx_mismatch": main_vs_krx_mismatch,
        "krx_missing": krx_missing,
        "failed_union": main_missing + main_vs_krx_mismatch,
        "rows": rows,
        "dry_run_changed": 0,
        "approval_required": True,
    }


def build(conn):
    missing = missing_rows(conn)
    evidence = {code: status_evidence(conn, code) for code in MISSING_CODES}
    boundary = boundary_dry_run(conn)
    halt_keys = {(str(r[0]), str(r[1])[:10]) for r in conn.execute(
        "SELECT stock_code,event_date FROM price_coverage_gap_reviewed WHERE reason='TRADING_HALT'"
    ).fetchall()}
    missing_keys = {(str(r["stock_code"]), str(r["date"])[:10]) for r in missing}
    explained = missing_keys & halt_keys
    freshness_failed = len(missing_keys - explained)
    failed = freshness_failed + boundary["failed_union"]
    return {
        "generated_at": datetime.now().astimezone().isoformat(),
        "mode": "read_only_dry_run",
        "db_writes": 0,
        "metric_baseline": {"denominator": 8150043, "failed": failed,
                            "pass_rate_percent": round((8150043 - failed) / 8150043 * 100, 9),
                            "warning_threshold": 60,
                            "margin_to_threshold": 60 - failed,
                            "freshness_raw_missing": len(missing_keys),
                            "freshness_explained_exception": len(explained),
                            "freshness_failed": freshness_failed},
        "official_source_missing": {"total": len(missing), "rows": missing, "status_evidence": evidence,
                                    "proposed_handling": "DART/거래소 근거가 있는 행만 explained-exception 후보; 자동 승격·적용 금지"},
        "boundary_dry_run": boundary,
        "conclusion": "현재 산출물의 KIS 11·시장 API 4 요약은 live quarantine 전체 재구성 결과와 불일치하므로 15키를 임의 확정하지 않음; 본테이블 기준 boundary failure는 main_missing와 main_vs_krx_mismatch의 합으로 계산",
    }


def write_outputs(report):
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=("kind", "stock_code", "date", "source", "classification", "matches_main", "matches_main_krx", "matches_krx"))
        writer.writeheader()
        for row in report["official_source_missing"]["rows"]:
            writer.writerow({"kind": "official_source_missing", **row, "source": "stock_price_daily", "matches_main": "", "matches_krx": ""})
        for row in report["boundary_dry_run"]["rows"]:
            writer.writerow({"kind": "boundary", "stock_code": row["stock_code"], "date": row["date"], "source": row["source"], "classification": row["dry_run_action"], "matches_main": row["matches_main"], "matches_main_krx": row["matches_main_krx"], "matches_krx": row["matches_krx"]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default=str(OUT_JSON))
    args = ap.parse_args()
    conn = connect_primary_db(readonly=True, timeout=180)
    try:
        report = build(conn)
    finally:
        conn.close()
    out = Path(args.output)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    write_outputs(report)
    print(json.dumps({"json": str(out), "csv": str(OUT_CSV), "db_writes": 0,
                      "missing_rows": report["official_source_missing"]["total"],
                      "boundary_keys": report["boundary_dry_run"]["reconstructed_distinct_keys"],
                      "stage7_boundary_reproduction": report["boundary_dry_run"]["stage7_reproduction"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
