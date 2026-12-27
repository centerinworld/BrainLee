from datetime import date, datetime
import sqlite3

import collection_health
from collection_health import DatasetContract, evaluate_contract


def test_parse_date_supports_contract_source_formats():
    assert collection_health._parse_date("202611") == date(2026, 11, 1)
    assert collection_health._parse_date("20261129") == date(2026, 11, 29)
    assert collection_health._parse_date("2026-11-29") == date(2026, 11, 29)


def test_monthly_current_month_is_not_stale_for_compact_yyyymm(tmp_path):
    db_path = tmp_path / "employment.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE wlb_monthly (data_ym TEXT)")
        conn.execute("INSERT INTO wlb_monthly VALUES ('202611')")

    contract = DatasetContract(
        "employment_wlb_test", "고용보험", db_path, "wlb_monthly", "data_ym",
        cadence="monthly", allowed_lag=0,
    )
    result = evaluate_contract(contract, now=datetime(2026, 11, 29, 12, 0))

    assert result["source_as_of"] == "202611"
    assert result["expected_as_of"] == "2026-11-29"
    assert result["lag"] == 0
    assert result["status"] == "healthy"
    assert result["issues"] == []


def test_monthly_lag_counts_days_since_month_end(tmp_path):
    db_path = tmp_path / "monthly.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE monthly (period TEXT)")
        conn.execute("INSERT INTO monthly VALUES ('202610')")

    contract = DatasetContract("monthly_test", "monthly", db_path, "monthly", "period", cadence="monthly")
    result = evaluate_contract(contract, now=datetime(2026, 11, 29, 12, 0))

    assert result["lag"] == 29  # 2026-10-31 -> 2026-11-29
