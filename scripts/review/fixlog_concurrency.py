"""Shared process-wide lock for ledger/data_fix_log repair writers."""

LOCK_NAME = "stock_dashboard:financial_ledger_and_data_fix_log:v1"


def acquire_global_write_lock(conn) -> None:
    ok = conn.execute("SELECT pg_try_advisory_lock(hashtext(%s))", (LOCK_NAME,)).fetchone()[0]
    if not ok:
        raise RuntimeError(f"[ABORT] global advisory lock busy: {LOCK_NAME}")


def release_global_write_lock(conn) -> None:
    conn.execute("SELECT pg_advisory_unlock(hashtext(%s))", (LOCK_NAME,)).fetchone()
