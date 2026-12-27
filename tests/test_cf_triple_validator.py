import sqlite3

import pytest

from collectors.cf_triple_validator import adjudicate, get_cf_values, upsert_flag


def test_get_cf_values_prefers_cfs_when_ofs_was_inserted_first():
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE cash_flow_data (
            id INTEGER PRIMARY KEY,
            stock_code TEXT,
            year INTEGER,
            is_annual INTEGER,
            data_source TEXT,
            report_type TEXT,
            operating_cf REAL,
            investing_cf REAL,
            cash_end REAL
        )
    """)
    conn.executemany("""
        INSERT INTO cash_flow_data
            (id, stock_code, year, is_annual, data_source, report_type,
             operating_cf, investing_cf, cash_end)
        VALUES (?, '000001', 2024, 1, 'dart_recollect_annual', ?, ?, ?, ?)
    """, [
        (1, 'OFS', 10.0, 20.0, 30.0),
        (2, 'CFS', 100.0, 200.0, 300.0),
    ])

    values = get_cf_values(conn, '000001', 2024)

    assert values['dart'] == {
        'operating_cf': 100.0,
        'investing_cf': 200.0,
        'cash_end': 300.0,
        'report_type': 'CFS',
    }


@pytest.mark.parametrize(
    ("dart", "fnguide", "seibro", "report_type", "reason"),
    [
        (None, None, None, "CFS", "no_comparable_source"),
        (None, None, 17_960.0, "CFS", "seibro_single_source"),
        (None, 17_960_000_000.0, None, "CFS", "fnguide_single_source"),
        (17_960_000_000.0, None, None, "CFS", "dart_single_source"),
        (17_960_000_000.0, None, None, "OFS", "dart_single_source"),
    ],
)
def test_adjudicate_single_or_no_source_is_structural(
    dart, fnguide, seibro, report_type, reason
):
    status, verdict, chosen = adjudicate(dart, fnguide, seibro, report_type)

    assert (status, verdict, chosen) == ("STRUCTURAL", reason, None)


def test_adjudicate_fnguide_and_seibro_without_dart_is_not_confirmed():
    status, verdict, chosen = adjudicate(None, 17_960_000_000.0, 17_960.0, "CFS")

    assert (status, verdict, chosen) == ("STRUCTURAL", "external_bundle_only", None)


def test_structural_result_does_not_downgrade_existing_confirmed_flag():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE cf_validation_flags (
            id INTEGER PRIMARY KEY, stock_code TEXT, year INTEGER, field TEXT,
            dart_value REAL, fnguide_value REAL, seibro_value REAL,
            status TEXT, ai_verdict TEXT, resolved_at TEXT, created_at TEXT
        )"""
    )
    conn.execute(
        """INSERT INTO cf_validation_flags
        (id, stock_code, year, field, status) VALUES
        (1, '000001', 2025, 'cash_end', 'CONFIRMED')"""
    )

    operation = upsert_flag(
        conn, "000001", 2025, "cash_end", None, None, None,
        "STRUCTURAL", "no_comparable_source", False,
    )

    assert operation == "skip_confirmed"
    assert conn.execute(
        "SELECT status FROM cf_validation_flags WHERE id=1"
    ).fetchone()[0] == "CONFIRMED"
