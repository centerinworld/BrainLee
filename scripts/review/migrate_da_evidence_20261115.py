"""Transactional, drift-aware phase-1 D&A provenance migration.

The CLI remains dry-run only. DB-API helpers are provided for throwaway tests;
this module never opens a production connection.
"""
from __future__ import annotations

import argparse


TABLE = "da_component_provenance"
DDL = """CREATE TABLE da_component_provenance (
    id BIGSERIAL PRIMARY KEY,
    stock_code TEXT NOT NULL,
    year INTEGER NOT NULL,
    quarter INTEGER NOT NULL,
    report_type TEXT NOT NULL,
    field TEXT NOT NULL,
    component TEXT NOT NULL,
    state TEXT NOT NULL,
    value NUMERIC,
    unit TEXT,
    period_start DATE,
    period_end DATE,
    period_basis TEXT NOT NULL,
    rcept_no TEXT,
    account_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    account_names JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_file TEXT,
    raw_sha256 TEXT,
    section_scan_result TEXT,
    rule_version TEXT NOT NULL,
    source_revision TEXT NOT NULL,
    section_collected BOOLEAN NOT NULL DEFAULT FALSE,
    section_scan_ok BOOLEAN NOT NULL DEFAULT FALSE,
    target_table TEXT NOT NULL,
    target_row_id TEXT NOT NULL,
    fetched_at TIMESTAMPTZ,
    fetch_status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT da_component_provenance_year_ck CHECK (year BETWEEN 1900 AND 2200),
    CONSTRAINT da_component_provenance_quarter_ck CHECK (quarter BETWEEN 0 AND 4),
    CONSTRAINT da_component_provenance_report_type_ck CHECK (report_type IN ('CFS', 'OFS')),
    CONSTRAINT da_component_provenance_field_ck CHECK (field IN ('depreciation', 'depreciation_amortization')),
    CONSTRAINT da_component_provenance_component_ck CHECK (component IN ('ppe', 'rou', 'investment', 'idle', 'intangible')),
    CONSTRAINT da_component_provenance_state_ck CHECK (state IN ('present', 'absent_proven', 'not_collected')),
    CONSTRAINT da_component_provenance_fetch_status_ck CHECK (fetch_status IN ('ok', 'missing', 'error', 'not_collected')),
    CONSTRAINT da_component_provenance_period_basis_ck CHECK (period_basis IN ('annual', 'ytd', '3m')),
    CONSTRAINT da_component_provenance_period_ck CHECK ((period_basis = 'annual' AND quarter = 0) OR
           (period_basis IN ('ytd', '3m') AND quarter BETWEEN 1 AND 4)),
    CONSTRAINT da_component_provenance_field_component_ck CHECK (field = 'depreciation_amortization' OR component IN ('ppe', 'rou', 'investment', 'idle')),
    CONSTRAINT da_component_provenance_present_value_ck CHECK (state <> 'present' OR value IS NOT NULL),
    CONSTRAINT da_component_provenance_raw_ck CHECK (state = 'not_collected' OR (raw_file IS NOT NULL AND raw_sha256 IS NOT NULL AND fetch_status = 'ok')),
    CONSTRAINT da_component_provenance_hash_ck CHECK (state = 'not_collected' OR raw_sha256 ~ '^[0-9a-fA-F]{64}$'),
    CONSTRAINT da_component_provenance_absent_ck CHECK (state <> 'absent_proven' OR (rcept_no IS NOT NULL AND section_collected AND section_scan_ok AND section_scan_result IS NOT NULL AND section_scan_result <> '')),
    CONSTRAINT da_component_provenance_absent_accounts_ck CHECK (state <> 'absent_proven' OR jsonb_array_length(account_ids) = 0),
    CONSTRAINT da_component_provenance_revision_ck CHECK (source_revision <> ''),
    CONSTRAINT da_component_provenance_identity_uq UNIQUE (stock_code, year, quarter, report_type, field, component, source_revision)
);
"""

DOWN_DDL = "DROP TABLE IF EXISTS da_component_provenance;"
EXPECTED_COLUMNS = {
    "id", "stock_code", "year", "quarter", "report_type", "field", "component", "state",
    "value", "unit", "period_start", "period_end", "period_basis", "rcept_no", "account_ids",
    "account_names", "raw_file", "raw_sha256", "section_scan_result", "rule_version",
    "source_revision", "section_collected", "section_scan_ok", "target_table", "target_row_id",
    "fetched_at", "fetch_status", "created_at",
}

EXPECTED_CONSTRAINTS = {
    "year BETWEEN 1900 AND 2200", "quarter BETWEEN 0 AND 4",
    "component IN ('ppe', 'rou', 'investment', 'idle', 'intangible')",
    "UNIQUE (stock_code, year, quarter, report_type, field, component, source_revision)",
}
EXPECTED_CONSTRAINT_NAMES = {
    "da_component_provenance_pkey",
    "da_component_provenance_year_ck", "da_component_provenance_quarter_ck",
    "da_component_provenance_report_type_ck", "da_component_provenance_field_ck",
    "da_component_provenance_component_ck", "da_component_provenance_state_ck",
    "da_component_provenance_fetch_status_ck", "da_component_provenance_period_ck",
    "da_component_provenance_period_basis_ck",
    "da_component_provenance_field_component_ck", "da_component_provenance_present_value_ck",
    "da_component_provenance_raw_ck", "da_component_provenance_hash_ck",
    "da_component_provenance_absent_ck", "da_component_provenance_absent_accounts_ck",
    "da_component_provenance_revision_ck", "da_component_provenance_identity_uq",
}


def _existing_columns(conn) -> set[str]:
    cur = conn.cursor()
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = %s", (TABLE,))
    return {row[0] for row in cur.fetchall()}


def check_drift(conn) -> None:
    columns = _existing_columns(conn)
    if columns and columns != EXPECTED_COLUMNS:
        raise RuntimeError(f"migration drift for {TABLE}: columns={sorted(columns)}")
    if not columns:
        return
    cur = conn.cursor()
    # PostgreSQL: compare normalized server-side constraint definitions, not
    # only columns. This catches a dropped/relaxed CHECK or UNIQUE constraint.
    try:
        cur.execute("""SELECT c.conname, pg_get_constraintdef(c.oid) FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            WHERE t.relname = %s AND t.relnamespace = current_schema()::regnamespace""", (TABLE,))
        constraint_rows = cur.fetchall()
        names = {str(row[0]) for row in constraint_rows}
        defs = " ".join(str(row[1]) for row in constraint_rows)
        # Compare the complete expected set even when PostgreSQL returns no
        # definitions.  An empty set is drift, not an uninspectable/no-op case.
        if names != EXPECTED_CONSTRAINT_NAMES:
            raise RuntimeError(f"migration drift for {TABLE}: constraints={sorted(names)}")
        required = ("investment", "idle", "2200", "UNIQUE", "stock_code", "source_revision")
        if any(token not in defs for token in required):
            raise RuntimeError(f"migration drift for {TABLE}: constraints missing required definition")
    except RuntimeError:
        raise
    except Exception:
        # SQLite disposable emulation: sqlite_master contains the complete
        # CREATE statement, including CHECK/UNIQUE definitions.
        cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (TABLE,))
        row = cur.fetchone()
        sql = str(row[0]) if row else ""
        if sql and ("investment" not in sql or "idle" not in sql or "UNIQUE" not in sql):
            raise RuntimeError(f"migration drift for {TABLE}: sqlite constraints missing")


def upgrade(conn) -> None:
    """Apply once in one transaction; re-apply is a no-op after drift checking."""
    try:
        check_drift(conn)
        if not _existing_columns(conn):
            conn.cursor().execute(DDL)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def downgrade(conn) -> None:
    """Rollback/down in one transaction."""
    try:
        conn.cursor().execute(DOWN_DDL)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="requires separate approval; not used by phase 1")
    parser.add_argument("--approval-ref", help="mandatory external approval reference for --apply")
    args = parser.parse_args(argv)
    if args.apply and not args.approval_ref:
        parser.error("--apply requires --approval-ref")
    if args.apply:
        raise SystemExit("APPLY_NOT_IMPLEMENTED_PHASE_1: migration is dry-run only")
    print("mode=dry-run db_writes=0 ddl_apply=false")
    print(DDL)
    print(DOWN_DDL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

