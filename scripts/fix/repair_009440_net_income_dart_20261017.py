#!/usr/bin/env python3
"""Retired 009440 repair candidate: audit live PostgreSQL and local DART only.

The former implementation targeted ``stock.db`` and confused consolidated total
profit/loss with the project's canonical CFS net-income definition (profit/loss
attributable to owners of the parent). It also ignored the next report's
restated prior-year value. Applying that proposal would corrupt live data.

The filename remains as a fail-closed compatibility guard for old handoffs.
``--apply`` is always refused.
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402

STOCK_CODE = "009440"
YEAR = 2024
ORIGINAL_TOTAL_VALUE = -4_984_549_580
ORIGINAL_PARENT_VALUE = 36_385_315_618
LATEST_RESTATED_PARENT_VALUE = 42_173_117_864


def _zip_text(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return "\n".join(
            archive.read(name).decode("utf-8", errors="replace")
            for name in archive.namelist()
            if name.lower().endswith(".xml")
        )


def _contains_value(text: str, value: int) -> bool:
    formatted = f"{abs(value):,}"
    if value < 0:
        return bool(re.search(rf"\({re.escape(formatted)}\)", text))
    return formatted in text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    if args.apply:
        print(
            "REFUSED: obsolete proposal. Live PostgreSQL already matches the "
            "latest restated parent-attributable DART value."
        )
        return 2

    report_2024 = DATA_ROOT / "data_raw/dart_doc/009440/2024_20250320001565.zip"
    report_2025 = DATA_ROOT / "data_raw/dart_doc/009440/2025_20260701000397.zip"
    text_2024 = _zip_text(report_2024)
    text_2025 = _zip_text(report_2025)
    evidence = {
        "2024_total_profit_loss": _contains_value(text_2024, ORIGINAL_TOTAL_VALUE),
        "2024_parent_attributable": _contains_value(text_2024, ORIGINAL_PARENT_VALUE),
        "2025_report_restated_2024_parent": _contains_value(
            text_2025, LATEST_RESTATED_PARENT_VALUE
        ),
    }

    with connect_primary_db(readonly=True) as conn:
        ledger = conn.execute(
            "SELECT id, quarter, net_income, data_source FROM financial_data "
            "WHERE stock_code=? AND year=? AND is_annual=1 AND report_type='CFS' "
            "ORDER BY quarter, id",
            (STOCK_CODE, YEAR),
        ).fetchall()
        canonical = conn.execute(
            "SELECT id, net_income, data_source, source_row_id, decision_reason "
            "FROM canonical_financial_data WHERE stock_code=? AND year=? "
            "AND is_annual=1 AND quarter=0 AND report_type='CFS'",
            (STOCK_CODE, YEAR),
        ).fetchone()

    print("source_evidence", evidence)
    print("ledger", [tuple(row) for row in ledger])
    print("canonical", tuple(canonical) if canonical else None)
    passed = (
        all(evidence.values())
        and canonical is not None
        and int(canonical[1]) == LATEST_RESTATED_PARENT_VALUE
        and any(int(row[2]) == LATEST_RESTATED_PARENT_VALUE for row in ledger)
    )
    print("verdict", "NO_CHANGE_LATEST_RESTATED_PARENT_MATCH" if passed else "REVIEW_REQUIRED")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
