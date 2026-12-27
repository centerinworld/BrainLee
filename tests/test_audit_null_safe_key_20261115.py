import sqlite3

from scripts.audit_all_page_data_quality import (
    CHECKS,
    TableCheck,
    _null_safe_key,
    audit_one,
)


def test_null_safe_key_casts_and_coalesces_each_component():
    expression = _null_safe_key("stock_code", "year", "quarter")

    assert expression == "ROW(stock_code, year, quarter)"
    assert "ROW(" in expression
    assert "||" not in expression


def test_audit_distinguishes_null_component_from_real_duplicate():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE sample (stock_code TEXT, year INTEGER, quarter INTEGER)")
    conn.executemany(
        "INSERT INTO sample VALUES (?, ?, ?)",
        [("AAA", 2024, None), ("AAA", 2024, 1), ("AAA", 2024, 1)],
    )

    result = audit_one(
        conn,
        TableCheck(
            "test",
            "sample",
            "sample",
            "stock_code,year,quarter",
            None,
            _null_safe_key("stock_code", "year", "quarter"),
        ),
    )

    assert result["distinct_keys"] == 2
    assert result["duplicate_keys"] == 1
    assert "duplicate_grain:1" in result["issues"]


def test_sqlite_key_generation_does_not_collide_on_null_sentinel_or_delimiter():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE sample (first TEXT, second TEXT)")
    conn.executemany(
        "INSERT INTO sample VALUES (?, ?)",
        [("<NULL>", "a|b"), (None, "a|b"), ("a|b", "c"), ("a|b", "c")],
    )

    expression = _null_safe_key("first", "second")
    result = audit_one(
        conn,
        TableCheck("test", "sample", "sample", "first,second", None, expression),
    )

    assert "ROW(" in expression
    assert "||" not in expression
    assert result["distinct_keys"] == 3
    assert result["duplicate_keys"] == 1


def test_consensus_targets_uses_one_typed_row_for_primary_or_natural_key():
    check = next(item for item in CHECKS if item.table == "consensus_targets")
    assert check.key_expr is not None
    assert "COALESCE" not in check.key_expr.upper()
    assert check.key_expr.upper().count("ROW(") == 1
    assert "CAST(report_idx AS TEXT)" in check.key_expr

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE consensus_targets ("
        "report_idx INTEGER, stock_code TEXT, report_date TEXT, "
        "securities_firm TEXT, analyst TEXT, report_title TEXT, target_price INTEGER)"
    )
    conn.executemany(
        "INSERT INTO consensus_targets VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (7, "AAA", "2026-01-01", "Firm", "Analyst", "Title", 100),
            (7, "BBB", "2026-01-02", "Other", "Other", "Other", 200),
            (None, "AAA", "2026-01-01", "Firm", "Analyst", "Title", 100),
            (None, "AAA", "2026-01-01", "Firm", "Analyst", "Title", 100),
        ],
    )
    result = audit_one(conn, check)
    assert result["distinct_keys"] == 2
    assert result["duplicate_keys"] == 2
