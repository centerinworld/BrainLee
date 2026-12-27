#!/usr/bin/env python3
"""Run an owner bundle against PostgreSQL TEMP shadows and roll it back."""
from __future__ import annotations
import argparse, importlib, os, runpy, sys, re
from pathlib import Path
from typing import Any

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CONN: Any = None

def get_rehearsal_conn() -> Any:
    if _CONN is None: raise RuntimeError("rehearsal connection is not active")
    return _CONN

class _CommitSafeConnection:
    def __init__(self, conn: Any): self._conn = conn
    @property
    def __class__(self): return self._conn.__class__
    def __getattr__(self, name: str) -> Any: return getattr(self._conn, name)
    def cursor(self, *args: Any, **kwargs: Any) -> Any:
        return _CommitSafeCursor(self._conn.cursor(*args, **kwargs))
    def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        _reject_transaction_control(statement)
        return self._conn.execute(statement, *args, **kwargs)
    def commit(self) -> None: self._conn.cursor().execute("SAVEPOINT pg_rehearsal_commit")
    def rollback(self) -> Any: return self._conn.rollback()

class _CommitSafeCursor:
    def __init__(self, cursor: Any): self._cursor = cursor
    def __enter__(self) -> "_CommitSafeCursor": self._cursor.__enter__(); return self
    def __exit__(self, *args: Any) -> Any: return self._cursor.__exit__(*args)
    def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
        _reject_transaction_control(statement)
        return self._cursor.execute(statement, *args, **kwargs)
    def __getattr__(self, name: str) -> Any: return getattr(self._cursor, name)

def _reject_transaction_control(statement: Any) -> None:
    sql = str(statement).lstrip().lstrip("(").strip().rstrip(";").upper()
    if re.match(r"^(COMMIT|END|ROLLBACK\s+TO)(?:\s|$)", sql):
        raise RuntimeError("pg_rehearsal blocks COMMIT/END/ROLLBACK TO on the shared connection")

def _checked_tables(raw: str) -> list[str]:
    tables = [x.strip() for x in raw.split(",") if x.strip()]
    if not tables or any(not _IDENT.match(x) for x in tables): raise SystemExit("--tables must contain SQL identifiers")
    return list(dict.fromkeys(tables))

def _load_env() -> None:
    path = Path(__file__).resolve().parents[2] / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1); os.environ.setdefault(key.strip(), value.strip().strip("\"'"))

def _count(conn: Any, table: str) -> int:
    cur = conn.cursor(); cur.execute(f"SELECT count(*) FROM {table}"); return int(cur.fetchone()[0])

def _public_counts(conn: Any, tables: list[str]) -> dict[str, int]:
    return {t: _count(conn, f"public.{t}") for t in tables}

def _public_write_stats(conn: Any, tables: list[str]) -> dict[str, tuple[int, int, int]]:
    cur = conn.cursor(); cur.execute("""SELECT c.relname, s.n_tup_ins, s.n_tup_upd, s.n_tup_del
      FROM pg_stat_xact_user_tables s JOIN pg_class c ON c.oid=s.relid
      JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND c.relname = ANY(%s)""", (tables,))
    return {r[0]: tuple(int(x or 0) for x in r[1:]) for r in cur.fetchall() if any(r[1:])}

def _sample_tables(sample: str, tables: list[str]) -> set[str]:
    """Return listed tables explicitly referenced by a sample SELECT."""
    lowered = sample.lower()
    return {table for table in tables if re.search(rf"\b(?:from|join)\s+(?:public\.)?{re.escape(table)}\b", lowered)}

def _install(conn: Any) -> None:
    global _CONN
    _CONN = _CommitSafeConnection(conn)
    # libpq consumers opened by the target (including psycopg.Connection.connect
    # and subprocesses) inherit this fail-closed read-only default.
    os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
    import db_compat
    db_compat.connect_primary_db = lambda **_: _CONN
    try:
        import psycopg
        psycopg.connect = lambda *_, **__: _CONN
    except ImportError: pass
    try:
        import sqlalchemy
        sqlalchemy.create_engine = lambda *_, **__: (_ for _ in ()).throw(
            RuntimeError("pg_rehearsal blocks SQLAlchemy engines; use the rehearsal connection"))
    except ImportError: pass

def _run_target(spec: list[str]) -> None:
    if not spec: raise SystemExit("missing target after --")
    if spec[0] in {"bash", "sh", "zsh"} or Path(spec[0]).suffix == ".sh":
        print("shell targets are not rehearsable; expose a module:function entrypoint accepting the rehearsal connection", file=sys.stderr)
        raise SystemExit(2)
    if ":" in spec[0] and not Path(spec[0]).exists():
        module, func = spec[0].split(":", 1); getattr(importlib.import_module(module), func)(_CONN, *spec[1:]); return
    path = Path(spec[0]).resolve(); old = sys.argv; sys.argv = [str(path), *spec[1:]]
    try: runpy.run_path(str(path), run_name="__main__")
    finally: sys.argv = old

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--tables", required=True); p.add_argument("--sample"); p.add_argument("target", nargs=argparse.REMAINDER)
    a = p.parse_args(argv); tables = _checked_tables(a.tables)
    if a.target and a.target[0] == "--": a.target = a.target[1:]
    _load_env(); sys.path.insert(0, str(Path(__file__).resolve().parents[2])); import psycopg
    dsn = os.getenv("POSTGRES_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not dsn: raise SystemExit("POSTGRES_DATABASE_URL or DATABASE_URL is required")
    conn = psycopg.connect(dsn.replace("postgresql+psycopg://", "postgresql://", 1)); before = _public_counts(conn, tables)
    try:
        conn.execute("BEGIN"); conn.execute("SET LOCAL search_path = pg_temp, public")
        sample_tables = _sample_tables(a.sample, tables) if a.sample else set()
        for table in tables:
            conn.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)")
            if a.sample and table in sample_tables: conn.execute(f"INSERT INTO {table} {a.sample}")
            print(f"shadow {table}: {conn.execute('SELECT to_regclass(%s)', (table,)).fetchone()[0]}")
        _install(conn); sys.modules.setdefault("pg_rehearsal", sys.modules[__name__]); _run_target(a.target)
        print("readback counts:", ", ".join(f"{t}={_count(conn, t)}" for t in tables))
        stats = _public_write_stats(conn, tables)
        if stats: raise RuntimeError(f"schema-qualified public write detected: {stats}")
        conn.rollback(); after = _public_counts(conn, tables)
        print("production counts before:", before); print("production counts after:", after)
        if before != after: raise RuntimeError("production counts changed")
        print("ROLLBACK: production counts unchanged"); return 0
    except Exception:
        conn.rollback(); raise
    finally: conn.close()

if __name__ == "__main__": raise SystemExit(main())
