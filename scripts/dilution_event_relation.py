"""Shared SQL relation for dilution consumers.

The base table is an append-only evidence ledger.  Product/reporting reads
must use the current-row view, but deployment may restart before the
approval-gated migration has run.  This module therefore bootstraps the view
only after the new columns exist and returns the base table as a safe,
temporary fallback otherwise.
"""

import logging
import sqlite3
from config import IS_POSTGRES

# MIGFIX compatibility path is intentionally explicit for production wrappers.

logger = logging.getLogger(__name__)

DILUTION_EVENTS_CURRENT = "dilution_events_current"

_SCHEMA_COLUMNS = {
    "is_current": "INTEGER NOT NULL DEFAULT 1",
    "superseded_by": "TEXT",
    "supersede_reason": "TEXT",
}


def _is_postgres(conn) -> bool:
    if isinstance(conn, sqlite3.Connection):
        return False
    if IS_POSTGRES:
        return True
    try:
        conn.execute("PRAGMA table_info(dilution_events)").fetchall()
        return False
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return True


def _columns(conn, postgres: bool) -> set[str]:
    if postgres:
        return {r[0] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=current_schema() AND table_name='dilution_events'"
        ).fetchall()}
    return {r[1] for r in conn.execute("PRAGMA table_info(dilution_events)").fetchall()}


def _view_exists(conn, postgres: bool) -> bool:
    if postgres:
        return bool(conn.execute(
            "SELECT 1 FROM information_schema.views "
            "WHERE table_schema=current_schema() AND table_name='dilution_events_current'"
        ).fetchone())
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='view' AND name='dilution_events_current'"
    ).fetchone())


def ensure_current_view(conn) -> str:
    """Return the safe relation name and bootstrap the view when possible."""
    postgres = _is_postgres(conn)
    columns = _columns(conn, postgres)
    try:
        for name, definition in _SCHEMA_COLUMNS.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE dilution_events ADD COLUMN {name} {definition}")
        # Refresh after ALTER TABLE. The initial snapshot is stale when an
        # older database lacked is_current; never create an unfiltered view.
        columns = _columns(conn, postgres)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.warning("could not bootstrap dilution_events schema", exc_info=True)
    has_current_flag = "is_current" in columns
    if not has_current_flag:
        logger.warning("dilution_events lacks is_current; using legacy relation")
        return "dilution_events"
    try:
        if _view_exists(conn, postgres):
            return DILUTION_EVENTS_CURRENT
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    try:
        select_sql = "SELECT * FROM dilution_events WHERE is_current = 1"
        if postgres:
            conn.execute("CREATE OR REPLACE VIEW dilution_events_current AS " + select_sql)
        else:
            conn.execute("CREATE VIEW IF NOT EXISTS dilution_events_current AS " + select_sql)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.warning("could not create dilution_events_current; using dilution_events", exc_info=True)
        return "dilution_events"
    return DILUTION_EVENTS_CURRENT
