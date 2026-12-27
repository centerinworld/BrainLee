#!/usr/bin/env python3
"""Daum Finance financial-summary collector (FnGuide-family, 2026-11-22).

Endpoint (verified 2026-11-22):
  GET https://finance.daum.net/api/quote/A{code}/financials
The quote-page Referer is mandatory for normal browser-like requests:
  Referer: https://finance.daum.net/quotes/A{code}
Without it the endpoint returns 403.  One response contains both ``QUARTER``
and ``YEAR`` arrays and values are already in KRW (not 억원).

Daum publishes ``netIncome`` as total net income.  It does not publish the
parent-owner split in this endpoint, so ``ni_parent`` is NULL unless a future
payload supplies an explicit parent field.  The current endpoint also does not
publish consensus estimates; explicit estimate markers are still honoured if
Daum adds them later.

Raw files: data_raw/daum_finance/<YYYYMMDD>/<code>_{quarter|annual}.json.gz
Table: daum_finance_api(...), one row per stock/fiscal period/estimate flag.

Examples:
  fetch_daum_finance_20261122.py --codes 005930,000660
  fetch_daum_finance_20261122.py --codes 005930 --dry-run   # no DB writes
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fin_norm as fn  # noqa: E402
import fiscal_period as fp  # noqa: E402

RAW = ROOT.parent / "data_raw" / "daum_finance"
URL = "https://finance.daum.net/api/quote/A{code}/financials"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://finance.daum.net/quotes/A{code}",
}
RATE_LIMIT_SECS = 0.3
DDL = """CREATE TABLE IF NOT EXISTS daum_finance_api (
    stock_code TEXT NOT NULL, fiscal_year INT NOT NULL, quarter INT NOT NULL, period_key TEXT NOT NULL,
    is_estimate BOOLEAN NOT NULL, revenue DOUBLE PRECISION, operating_profit DOUBLE PRECISION,
    net_income DOUBLE PRECISION, ni_parent DOUBLE PRECISION, unit TEXT NOT NULL,
    fetched_at TEXT NOT NULL, raw_file TEXT,
    PRIMARY KEY (stock_code, fiscal_year, quarter, is_estimate))"""

_ESTIMATE_KEYS = ("isEstimate", "is_estimate", "estimate", "isConsensus", "isForecast", "forecast")
_TRUE_MARKERS = {"Y", "YES", "TRUE", "1", "E", "ESTIMATE", "FORECAST", "CONSENSUS"}
_PARENT_KEYS = (
    "parentNetIncome", "netIncomeParent", "netIncomeAttributableToOwners",
    "net_income_parent", "ni_parent",
)


def _num(value: Any) -> float | None:
    if value in (None, "", "-", "N/A"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _first_num(row: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        if row.get(key) is not None:
            value = _num(row.get(key))
            if value is not None:
                return value
    return None


def _estimate(row: dict[str, Any]) -> bool:
    for key in _ESTIMATE_KEYS:
        value = row.get(key)
        if value is None:
            continue
        if isinstance(value, str):
            if value.strip().upper() in _TRUE_MARKERS:
                return True
        elif bool(value):
            return True
    return False


def _period_key(date_value: Any) -> str | None:
    """Normalize Daum's first-of-month date to the fiscal period YYYYMM.

    Daum uses values such as ``2026-09-01`` (not period-end dates), while
    ``fin_norm.fiscal_key_from_period_end`` accepts a calendar year/month.
    Do not slice arbitrary strings: timestamps, slash-separated dates, and
    numeric YYYYMM values otherwise produced malformed fiscal keys or zeros.
    """
    if date_value in (None, ""):
        return None
    text = str(date_value).strip()
    match = re.search(r"(20\d{2})[-./](\d{1,2})", text)
    if match:
        year, month = int(match.group(1)), int(match.group(2))
    else:
        digits = re.sub(r"\D", "", text)
        if len(digits) < 6:
            return None
        year, month = int(digits[:4]), int(digits[4:6])
    if not 1 <= month <= 12:
        return None
    return f"{year:04d}{month:02d}"


def parse(code: str, payload: dict[str, Any]) -> list[tuple]:
    """Return DB-shaped rows from one saved Daum ``financials`` response."""
    data = (payload or {}).get("data") or {}
    out: list[tuple] = []
    for section, annual in (("QUARTER", False), ("YEAR", True)):
        for row in data.get(section) or []:
            key = _period_key(row.get("date"))
            if not key:
                continue
            fiscal = fn.fiscal_key_from_period_end(code, key, annual)
            if not fiscal:
                continue
            revenue = _first_num(row, ("sales", "revenue"))
            operating_profit = _first_num(row, ("operatingProfit", "operating_profit"))
            net_income = _first_num(row, ("netIncome", "net_income"))
            ni_parent = _first_num(row, _PARENT_KEYS)
            if all(value is None for value in (revenue, operating_profit, net_income, ni_parent)):
                continue
            quarter = 0 if annual else fiscal[1]
            out.append((code, fiscal[0], quarter, key, _estimate(row), revenue,
                        operating_profit, net_income, ni_parent, "KRW"))
    return out


def _paths(code: str, day: str) -> tuple[Path, Path]:
    base = RAW / day
    return base / f"{code}_quarter.json.gz", base / f"{code}_annual.json.gz"


def _reuse_raw(quarter_path: Path, annual_path: Path) -> dict[str, Any] | None:
    for source in (quarter_path, annual_path):
        if not source.exists():
            continue
        try:
            raw_bytes = source.read_bytes()
            payload = json.loads(gzip.decompress(raw_bytes))
        except (OSError, ValueError, gzip.BadGzipFile):
            continue
        for target in (quarter_path, annual_path):
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw_bytes)
        return payload
    return None


def fetch(code: str, day: str, session: requests.Session | None = None):
    """Fetch one response, reusing a same-day raw file when present.

    Returns ``(payload, network_used)``.  ``network_used`` is True for every
    successful or terminal HTTP request so callers can rate-limit the next call.
    """
    quarter_path, annual_path = _paths(code, day)
    cached = _reuse_raw(quarter_path, annual_path)
    if cached is not None:
        return cached, False

    client = session or requests.Session()
    headers = {key: value.format(code=code) for key, value in HEADERS.items()}
    for attempt in range(3):
        try:
            response = client.get(URL.format(code=code), headers=headers, timeout=15)
            if response.status_code == 200:
                payload = response.json()
                raw_bytes = gzip.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
                quarter_path.parent.mkdir(parents=True, exist_ok=True)
                for target in (quarter_path, annual_path):
                    temp = target.with_name(target.name + ".tmp")
                    temp.write_bytes(raw_bytes)
                    temp.replace(target)
                return payload, True
            if response.status_code in (400, 404):
                return None, True
        except (OSError, ValueError, requests.RequestException):
            pass
        time.sleep(2 + attempt * 2)
    return None, True


def _split_codes(text: str) -> list[str]:
    codes = []
    for value in text.replace(",", " ").split():
        code = value.strip().upper()
        if code.startswith("A") and len(code) > 1:
            code = code[1:]
        if code:
            codes.append(code.zfill(6))
    return codes


def _codes_from_db(conn) -> list[str]:
    try:
        return [row[0] for row in conn.execute(
            "SELECT DISTINCT stock_code FROM financial_field_verification ORDER BY 1"
        ).fetchall()]
    except Exception:
        return []


def _try_readonly_conn():
    try:
        from db_compat import connect_primary_db
        return connect_primary_db(timeout=30, readonly=True)
    except Exception:
        return None


def _configure_fiscal(codes: list[str], conn) -> None:
    if conn is not None:
        try:
            fp.fiscal_month_map(conn)
            # The read-only connection may not contain a configured fiscal
            # month for every code in a Daum capture.  Preserve known mappings
            # and use the documented December default only for missing codes.
            fp._CACHE["map"].update({code: fp._CACHE["map"].get(code, 12) for code in codes})
            fp._CACHE["at"] = time.time()
            return
        except Exception:
            pass
    fp._CACHE = {"at": time.time(), "map": {code: 12 for code in codes}, "reit": set()}


def _write_rows(conn, rows: list[tuple]) -> None:
    conn.executemany("""INSERT INTO daum_finance_api VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT (stock_code, fiscal_year, quarter, is_estimate) DO UPDATE SET
        period_key=EXCLUDED.period_key, revenue=EXCLUDED.revenue,
        operating_profit=EXCLUDED.operating_profit, net_income=EXCLUDED.net_income,
        ni_parent=EXCLUDED.ni_parent, unit=EXCLUDED.unit,
        fetched_at=EXCLUDED.fetched_at, raw_file=EXCLUDED.raw_file""", rows)
    for row in rows:
        if not row[4]:
            conn.execute(
                "DELETE FROM daum_finance_api WHERE stock_code=? AND fiscal_year=? AND quarter=? AND is_estimate",
                (row[0], row[1], row[2]),
            )
    conn.commit()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--codes", default="", help="comma- or space-separated stock codes")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="fetch/parse/print only; never open a writable DB")
    args = ap.parse_args()

    conn = None
    read_conn = None
    if args.dry_run:
        read_conn = _try_readonly_conn()
    else:
        from db_compat import connect_primary_db
        conn = connect_primary_db(timeout=600)
        conn.execute(DDL)
        conn.commit()

    codes = _split_codes(args.codes)
    if not codes:
        lookup = conn or read_conn
        codes = _codes_from_db(lookup) if lookup is not None else []
    if args.limit:
        codes = codes[:args.limit]
    if not codes:
        ap.error("--codes is required when the primary DB is unavailable")

    _configure_fiscal(codes, conn or read_conn)
    day = datetime.now().strftime("%Y%m%d")
    session = requests.Session()
    output: list[tuple] = []
    estimate_rows = 0
    try:
        for index, code in enumerate(codes, 1):
            payload, network_used = fetch(code, day, session)
            if network_used:
                time.sleep(RATE_LIMIT_SECS)
            parsed = parse(code, payload) if payload else []
            stamp = datetime.now().isoformat(timespec="seconds")
            rows = []
            for row in parsed:
                quarter_path, annual_path = _paths(code, day)
                raw_file = annual_path if row[2] == 0 else quarter_path
                rows.append(row + (stamp, str(raw_file)))
            output.extend(rows)
            estimate_rows += sum(1 for row in rows if row[4])
            if conn is not None and rows:
                _write_rows(conn, rows)
            if index % 200 == 0:
                print(json.dumps({"processed": index, "rows": len(output)}, ensure_ascii=False), flush=True)
    finally:
        if read_conn is not None:
            read_conn.close()
        if conn is not None:
            conn.close()

    if args.dry_run:
        columns = ("stock_code", "fiscal_year", "quarter", "period_key", "is_estimate", "revenue",
                   "operating_profit", "net_income", "ni_parent", "unit", "fetched_at", "raw_file")
        print(json.dumps({
            "codes": len(codes), "rows": [dict(zip(columns, row)) for row in output],
            "estimate_rows": estimate_rows,
        }, ensure_ascii=False))
    else:
        print(json.dumps({"codes": len(codes), "rows": len(output), "estimate_rows": estimate_rows}))


if __name__ == "__main__":
    main()
