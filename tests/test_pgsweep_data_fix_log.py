from pathlib import Path


MIGRATION = Path(__file__).parents[1] / "scripts/migrations/dedup_dart_major_holders_20261125.py"


def test_dedup_migration_uses_canonical_data_fix_log_columns():
    source = MIGRATION.read_text()
    assert "CREATE TABLE IF NOT EXISTS data_fix_log" not in source
    assert "fixed_at, table_name, scope, row_count, fix_rule" in source
    assert "new_value_summary, source, run_id" in source
    assert "dedup_dart_major_holders_20261125" in source
