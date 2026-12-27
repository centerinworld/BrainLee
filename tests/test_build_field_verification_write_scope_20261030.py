from scripts.review.build_field_verification_20261003 import MEASUREMENT_WRITE_TABLES

def test_measurement_write_allowlist_excludes_ledger_tables():
    assert MEASUREMENT_WRITE_TABLES == {
        'financial_field_verification', 'financial_field_verification_history',
        'data_quality_metrics_daily', 'financial_field_exception',
    }


def test_daily_mode_connection_is_not_read_only():
    # KPICOVER4 regression: daily measurement writes tables, so only
    # coverage-report / dry-run may open the connection read-only.
    from pathlib import Path
    src = Path("scripts/review/build_field_verification_20261003.py").read_text(encoding="utf-8")
    assert "readonly=bool(args.coverage_report or args.dry_run)" in src
    assert "connect_primary_db(timeout=900, readonly=True)" not in src
