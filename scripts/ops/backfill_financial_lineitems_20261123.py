#!/usr/bin/env python3
"""Build a reviewable DART -> P0 line-item candidate set.

This command never updates ``financial_data``.  It reads saved DART raw files,
joins their fiscal keys to existing rows when a read-only primary connection
is available, and writes a JSON candidate for an explicitly reviewed later
operation.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fin_norm  # noqa: E402

FIELDS = ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense",
          "discontinued_ops_income", "interest_expense")
FILE_RE = re.compile(r"^(\d{4})_([0-4])_(CFS|OFS)\.json\.gz$")
DEFAULT_RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
DEFAULT_OUTPUT = Path(
    "/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120/ITEMS2/"
    "financial_lineitems_candidates_20261123.json"
)


def _read_existing(conn, since_year: int) -> dict[tuple, dict]:
    if conn is None:
        return {}
    try:
        rows = conn.execute(
            """SELECT stock_code,year,quarter,is_annual,report_type,
                      gross_profit,cost_of_sales,pretax_income,tax_expense,discontinued_ops_income,interest_expense
               FROM financial_data WHERE year>=?""",
            (since_year,),
        ).fetchall()
    except Exception:
        return {}
    return {
        (str(row[0]), int(row[1]), int(row[2] or 0), bool(row[3]), str(row[4] or "CFS")): {
            field: row[index] for index, field in enumerate(FIELDS, start=5)
        }
        for row in rows
    }


def _fiscal_key(code: str, bsns_year: int, quarter: int) -> tuple[int, int]:
    try:
        return tuple(fin_norm.to_fiscal(code, bsns_year, quarter, is_annual=quarter == 0))
    except Exception:
        # December fiscal year is the documented safe default when a local
        # review database has no fiscal-month configuration for this code.
        return bsns_year, quarter


def _read_rows(path: Path):
    try:
        payload = gzip.decompress(path.read_bytes())
    except (OSError, gzip.BadGzipFile):
        payload = path.read_bytes()
    value = json.loads(payload)
    return value.get("list") or [] if isinstance(value, dict) else value


def _values_for_period(raw_root: Path, code: str, fiscal_year: int, fiscal_q: int, report_type: str, path: Path) -> dict:
    """Return one consistent current-period basis, including Q4 D-6."""
    if fiscal_q != 4:
        return fin_norm.canonical_values_from_rows(_read_rows(path), report_type, col="thstrm_amount")
    annual_by, annual_bq = fin_norm.dart_key_for_fiscal(code, fiscal_year, 0)
    q3_by, q3_bq = fin_norm.dart_key_for_fiscal(code, fiscal_year, 3)
    annual_path = raw_root / code / f"{annual_by}_{annual_bq}_{report_type}.json.gz"
    q3_path = raw_root / code / f"{q3_by}_{q3_bq}_{report_type}.json.gz"
    annual = fin_norm.canonical_values_from_rows(_read_rows(annual_path), report_type, col="thstrm_amount") if annual_path.exists() else {}
    q3 = fin_norm.canonical_values_from_rows(_read_rows(q3_path), report_type, col="thstrm_add_amount") if q3_path.exists() else {}
    return {
        field: annual[field] - q3[field]
        for field in CANONICAL_Q4_FIELDS
        if field in annual and field in q3
    }


CANONICAL_Q4_FIELDS = (
    "revenue", "operating_profit", "gross_profit", "cost_of_sales", "pretax_income",
    "tax_expense", "discontinued_ops_income", "interest_expense", "net_income",
)


def build_candidates(raw_root: Path, since_year: int = 2023, conn=None) -> dict:
    if conn is not None:
        try:
            fiscal_rows = conn.execute(
                "SELECT stock_code,config_value FROM stock_collection_config "
                "WHERE config_key='fs_quirk:fiscal_month'"
            ).fetchall()
            fin_norm.fiscal_period._CACHE = {
                "at": __import__("time").time(),
                "map": {str(row[0]): int(row[1]) for row in fiscal_rows if str(row[1]).isdigit()},
                "reit": set(),
            }
        except Exception:
            pass
    existing = _read_existing(conn, since_year)
    candidates = []
    counts = Counter()
    files_seen = 0
    for path in sorted(raw_root.glob("*/*.json.gz")):
        match = FILE_RE.match(path.name)
        if not match:
            continue
        code = path.parent.name
        bsns_year, dart_q, report_type = match.group(1), int(match.group(2)), match.group(3)
        try:
            rows = _read_rows(path)
        except (OSError, ValueError, gzip.BadGzipFile, json.JSONDecodeError):
            continue
        fiscal_year, fiscal_q = _fiscal_key(code, int(bsns_year), dart_q)
        if fiscal_year < since_year:
            continue
        values = _values_for_period(raw_root, code, fiscal_year, fiscal_q, report_type, path)
        files_seen += 1
        key = (code, fiscal_year, fiscal_q, dart_q == 0, report_type)
        old = existing.get(key, {})
        fill = {field: values.get(field) for field in FIELDS if values.get(field) is not None and old.get(field) is None}
        for field, value in fill.items():
            counts[field] += 1
        if not fill:
            continue
        candidates.append({
            "key": {
                "stock_code": code, "year": fiscal_year, "quarter": fiscal_q,
                "is_annual": dart_q == 0, "report_type": report_type,
            },
            "raw_file": str(path),
            "raw_dart_year": int(bsns_year),
            "raw_dart_quarter": dart_q,
            "values": fill,
            "existing": {field: old.get(field) for field in FIELDS},
        })
    return {
        "mode": "dry-run",
        "db_writes": 0,
        "raw_root": str(raw_root),
        "since_year": since_year,
        "files_seen": files_seen,
        "candidate_rows": len(candidates),
        "candidate_counts_by_item": {field: counts[field] for field in FIELDS},
        "candidates": candidates,
    }


def _connect(args):
    if args.db_path:
        return sqlite3.connect(f"file:{Path(args.db_path).resolve()}?mode=ro", uri=True)
    try:
        from db_compat import connect_primary_db
        return connect_primary_db(timeout=60, readonly=True)
    except Exception:
        return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-root", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--since-year", type=int, default=2023)
    parser.add_argument("--db-path", default="", help="SQLite read-only database for existing-value checks")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    conn = _connect(args)
    try:
        result = build_candidates(args.raw_root, args.since_year, conn)
    finally:
        if conn is not None:
            conn.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "candidates"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
