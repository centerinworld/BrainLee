#!/usr/bin/env python3
"""Install the append-only price-history write ledger.

Dry-run is the default.  Applying the PostgreSQL schema requires an explicit
approval reference and verifies the catalog state before committing.
"""

from __future__ import annotations

import argparse
import json


DDL = """
CREATE TABLE IF NOT EXISTS price_history_write_ledger (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL,
    source TEXT NOT NULL,
    start_date DATE,
    end_date DATE,
    inserted_rows INTEGER NOT NULL DEFAULT 0 CHECK (inserted_rows >= 0),
    updated_rows INTEGER NOT NULL DEFAULT 0 CHECK (updated_rows >= 0),
    old_close_checksum TEXT,
    new_close_checksum TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION price_history_write_ledger_immutable()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'price_history_write_ledger is append-only';
END;
$$;

DROP TRIGGER IF EXISTS price_history_write_ledger_no_update ON price_history_write_ledger;
CREATE TRIGGER price_history_write_ledger_no_update
BEFORE UPDATE ON price_history_write_ledger
FOR EACH ROW EXECUTE FUNCTION price_history_write_ledger_immutable();

DROP TRIGGER IF EXISTS price_history_write_ledger_no_delete ON price_history_write_ledger;
CREATE TRIGGER price_history_write_ledger_no_delete
BEFORE DELETE ON price_history_write_ledger
FOR EACH ROW EXECUTE FUNCTION price_history_write_ledger_immutable();

DROP TRIGGER IF EXISTS price_history_write_ledger_no_truncate ON price_history_write_ledger;
CREATE TRIGGER price_history_write_ledger_no_truncate
BEFORE TRUNCATE ON price_history_write_ledger
FOR EACH STATEMENT EXECUTE FUNCTION price_history_write_ledger_immutable();
""".strip()

TABLE = "price_history_write_ledger"
EXPECTED_COLUMNS = {
    ("id", "bigint"), ("run_id", "text"), ("source", "text"),
    ("start_date", "date"), ("end_date", "date"),
    ("inserted_rows", "integer"), ("updated_rows", "integer"),
    ("old_close_checksum", "text"), ("new_close_checksum", "text"),
    ("created_at", "timestamp with time zone"),
}
EXPECTED_TRIGGERS = {
    "price_history_write_ledger_no_update",
    "price_history_write_ledger_no_delete",
    "price_history_write_ledger_no_truncate",
}


def readback(conn):
    table = conn.execute(
        "SELECT to_regclass('public.price_history_write_ledger')"
    ).fetchone()[0]
    columns = {
        tuple(row) for row in conn.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name=%s",
            (TABLE,),
        ).fetchall()
    }
    triggers = {
        row[0] for row in conn.execute(
            "SELECT tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relname=%s AND NOT t.tgisinternal",
            (TABLE,),
        ).fetchall()
    }
    return {
        "table": table == TABLE,
        "columns": columns == EXPECTED_COLUMNS,
        "triggers": EXPECTED_TRIGGERS.issubset(triggers),
        "table_name": table,
        "column_names": sorted(columns),
        "trigger_names": sorted(triggers),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default="")
    args = parser.parse_args(argv)

    if not args.apply:
        print(json.dumps({
            "mode": "dry-run",
            "existence_status": "not_checked",
            "ddl": DDL,
            "db_writes": 0,
        }, ensure_ascii=False, indent=2))
        return 0
    if not args.approval_ref.strip():
        raise SystemExit("--apply requires --approval-ref <non-empty-ref>")

    from db_compat import connect_primary_db

    conn = connect_primary_db()
    try:
        conn.execute("BEGIN")
        conn.execute(DDL)
        status = readback(conn)
        if not all(status[key] for key in ("table", "columns", "triggers")):
            conn.rollback()
            raise RuntimeError(f"readback mismatch; rolled back: {status}")
        conn.commit()
        print(json.dumps({"mode": "apply", "approval_ref": args.approval_ref,
                          "readback": status}, ensure_ascii=False, indent=2))
        return 0
    except Exception:
        try:
            conn.rollback()
        finally:
            conn.close()
        raise
    finally:
        if not getattr(conn, "closed", False):
            conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
