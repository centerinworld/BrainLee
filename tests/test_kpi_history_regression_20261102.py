from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/review/build_field_verification_20261003.py"


def test_history_compares_immediately_previous_run_not_any_old_row():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "ORDER BY verified_at DESC LIMIT 1" in src
    assert "h.status IS DISTINCT FROM v.status" in src
    assert "h.db_value IS DISTINCT FROM v.db_value" in src


def test_current_table_insert_is_batched():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "range(0, len(rows), 5000)" in src
    assert "measurement_executemany" in src


def test_history_does_not_use_any_historical_identical_row_as_suppression():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "WHERE NOT EXISTS (" not in src[src.index("INSERT INTO financial_field_verification_history"):src.index("DELETE FROM financial_field_verification")]


def test_history_delta_resolves_latest_run_once_with_covering_index():
    src = SCRIPT.read_text(encoding="utf-8")
    assert "HISTORY_LATEST_INDEX" in src
    delta = src[src.index("WITH latest AS"):src.index("measurement_execute(conn, \"DELETE FROM financial_field_verification\")")]
    assert "LEFT JOIN latest ON TRUE" in delta
    assert "latest.run_id IS NULL" in delta
    assert "CROSS JOIN latest" not in delta
    assert "CROSS JOIN LATERAL" not in delta


def test_history_delta_preserves_first_run_when_history_is_empty():
    src = SCRIPT.read_text(encoding="utf-8")
    delta = src[src.index("WITH latest AS"):src.index("measurement_execute(conn, \"DELETE FROM financial_field_verification\")")]
    assert "LEFT JOIN latest ON TRUE" in delta
    assert "WHERE latest.run_id IS NULL" in delta
