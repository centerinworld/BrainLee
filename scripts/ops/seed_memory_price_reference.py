"""Plan/apply the curated data-center memory-price reference points.

Default mode is a no-write plan.  The explicit ``--apply`` mode is the
operator-controlled database operation; this agent does not run it.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from uuid import uuid4

from db_compat import connect_primary_db
from memory_price_datacenter import REFERENCE_SEED_ROWS


def ensure_reference_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_price_reference (
            reference_date DATE NOT NULL,
            product TEXT NOT NULL,
            price REAL NOT NULL,
            unit TEXT NOT NULL,
            kind TEXT NOT NULL CHECK (kind IN ('reported', 'forecast', 'compensation_reference')),
            source_name TEXT NOT NULL,
            source_url TEXT NOT NULL,
            publication_date DATE,
            evidence_phrase TEXT,
            confidence TEXT NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
            note TEXT,
            superseded BOOLEAN NOT NULL DEFAULT FALSE,
            display_default BOOLEAN NOT NULL DEFAULT TRUE,
            qoq_low REAL,
            qoq_high REAL,
            band_source TEXT,
            PRIMARY KEY (reference_date, product, kind, source_name)
        )
        """
    )
    try:
        columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(memory_price_reference)").fetchall()}
    except Exception:
        columns = {
            str(row[0])
            for row in conn.execute(
                """SELECT column_name
                   FROM information_schema.columns
                   WHERE table_schema = current_schema()
                     AND table_name = 'memory_price_reference'"""
            ).fetchall()
        }
    for column, definition in (("publication_date", "DATE"), ("evidence_phrase", "TEXT"),
                               ("superseded", "BOOLEAN NOT NULL DEFAULT FALSE"),
                               ("display_default", "BOOLEAN NOT NULL DEFAULT TRUE"),
                               ("qoq_low", "REAL"), ("qoq_high", "REAL"), ("band_source", "TEXT")):
        if columns and column not in columns:
            conn.execute(f"ALTER TABLE memory_price_reference ADD COLUMN {column} {definition}")
    # The original table allowed only reported/forecast.  Replace that
    # constraint in the explicit apply path so the auditable compensation
    # reference can be stored without changing any values.
    try:
        conn.execute("ALTER TABLE memory_price_reference DROP CONSTRAINT IF EXISTS memory_price_reference_kind_check")
        conn.execute(
            "ALTER TABLE memory_price_reference ADD CONSTRAINT memory_price_reference_kind_check "
            "CHECK (kind IN ('reported', 'forecast', 'compensation_reference'))"
        )
    except Exception as exc:
        if "sqlite" not in str(type(conn)).lower():
            raise


def _ensure_write_audit_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memory_price_write_audit (
            run_id TEXT NOT NULL,
            table_name TEXT NOT NULL,
            row_key TEXT NOT NULL,
            approval_ref TEXT NOT NULL,
            before_json TEXT,
            after_json TEXT NOT NULL,
            verification_status TEXT NOT NULL DEFAULT 'pending',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            verified_at TIMESTAMP,
            PRIMARY KEY (run_id, table_name, row_key)
        )
        """
    )


def _read_reference(conn, row: dict):
    return conn.execute(
        """SELECT reference_date, product, price, unit, kind, source_name, source_url,
                  publication_date, evidence_phrase, confidence, note,
                  superseded, display_default, qoq_low, qoq_high, band_source
           FROM memory_price_reference
           WHERE reference_date=? AND product=? AND kind=? AND source_name=?""",
        (row["date"], row["product"], row["kind"], row["source_name"]),
    ).fetchone()


def _verify_rows(conn, rows: list[dict]) -> None:
    columns = ("date", "product", "price", "unit", "kind", "source_name", "source_url",
               "publication_date", "evidence_phrase", "confidence", "note", "superseded",
               "display_default", "qoq_low", "qoq_high", "band_source")
    for row in rows:
        actual = _read_reference(conn, row)
        if actual is None:
            raise RuntimeError(f"post-write readback missing {row['date']}/{row['product']}/{row['source_name']}")
        actual_map = dict(zip(columns, actual))
        for column in columns:
            expected = row.get(column)
            if column == "superseded":
                expected = row.get(column, False)
            elif column == "display_default":
                expected = row.get(column, True)
            if column in {"qoq_low", "qoq_high", "band_source"}:
                expected = row.get(column)
            if expected is None and actual_map.get(column) is None:
                continue
            if isinstance(expected, (int, float)):
                if float(expected) != float(actual_map.get(column)):
                    raise RuntimeError(f"post-write readback mismatch {row['product']} field={column}")
            elif str(expected) != str(actual_map.get(column)):
                raise RuntimeError(f"post-write readback mismatch {row['product']} field={column}")


def apply_seed(conn, rows=REFERENCE_SEED_ROWS, *, approval_ref: str = "", max_rows: int = 1000,
               readback_conn=None) -> int:
    if rows and not approval_ref.strip():
        raise ValueError("approval_ref is required for reference seed writes")
    if max_rows < 1:
        raise ValueError("max_rows must be positive")
    if len(rows) > max_rows:
        raise ValueError(f"refusing {len(rows)} rows; max_rows is {max_rows}")
    ensure_reference_table(conn)
    _ensure_write_audit_table(conn)
    run_id = f"memory_reference_{date.today().isoformat()}_{uuid4().hex}"
    conn.execute("BEGIN")
    try:
        for row in rows:
            before = _read_reference(conn, row)
            before_values = dict(zip(
                ("reference_date", "product", "price", "unit", "kind", "source_name", "source_url",
                 "publication_date", "evidence_phrase", "confidence", "note", "superseded",
                 "display_default", "qoq_low", "qoq_high", "band_source"), before
            )) if before is not None else None
            conn.execute(
                """INSERT INTO memory_price_write_audit
                   (run_id, table_name, row_key, approval_ref, before_json, after_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (run_id, "memory_price_reference", f"{row['date']}|{row['product']}|{row['kind']}|{row['source_name']}",
                 approval_ref.strip(), json.dumps(before_values, default=str), json.dumps(row, default=str)),
            )
        for row in rows:
            conn.execute(
                """
                INSERT INTO memory_price_reference
                  (reference_date, product, price, unit, kind, source_name,
                   source_url, publication_date, evidence_phrase, confidence, note,
                   superseded, display_default, qoq_low, qoq_high, band_source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (reference_date, product, kind, source_name) DO UPDATE SET
                  price=excluded.price, unit=excluded.unit, source_url=excluded.source_url,
                  publication_date=excluded.publication_date, evidence_phrase=excluded.evidence_phrase,
                  confidence=excluded.confidence, note=excluded.note,
                  superseded=excluded.superseded, display_default=excluded.display_default,
                  qoq_low=excluded.qoq_low, qoq_high=excluded.qoq_high, band_source=excluded.band_source
                """,
                (row["date"], row["product"], row["price"], row["unit"], row["kind"], row["source_name"],
                 row["source_url"], row.get("publication_date"), row.get("evidence_phrase"),
                 row["confidence"], row.get("note"), row.get("superseded", False),
                 row.get("display_default", True), row.get("qoq_low"), row.get("qoq_high"),
                 row.get("band_source") or row.get("parameter_source")),
            )
        _verify_rows(conn, rows)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    _verify_rows(readback_conn or conn, rows)
    conn.execute(
        "UPDATE memory_price_write_audit SET verification_status='verified', verified_at=? WHERE run_id=?",
        (datetime.now().replace(microsecond=0), run_id),
    )
    conn.commit()
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed data-center memory reference prices")
    parser.add_argument("--apply", action="store_true", help="write the idempotent seed to PostgreSQL")
    parser.add_argument("--confirm-apply", action="store_true", help="explicitly confirm the approved write")
    parser.add_argument("--approval-ref", default="", help="non-empty approval/audit reference for --apply")
    parser.add_argument("--max-rows", type=int, default=1000, help="hard row cap for --apply")
    args = parser.parse_args(argv)
    if not args.apply:
        for row in REFERENCE_SEED_ROWS:
            print(f"PLAN {row['date']} {row['product']} {row['price']} {row['kind']} {row['source_name']}")
        print(f"dry-run: {len(REFERENCE_SEED_ROWS)} rows planned; no database connection opened")
        return 0

    if not args.confirm_apply:
        parser.error("--confirm-apply is required with --apply")
    if not args.approval_ref.strip():
        parser.error("--approval-ref is required with --apply")
    conn = connect_primary_db(timeout=30)
    readback_conn = connect_primary_db(timeout=30, readonly=True)
    try:
        count = apply_seed(conn, approval_ref=args.approval_ref, max_rows=args.max_rows, readback_conn=readback_conn)
        print(f"applied: {count} reference rows; approval_ref={args.approval_ref}")
        return 0
    finally:
        readback_conn.close()
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())

