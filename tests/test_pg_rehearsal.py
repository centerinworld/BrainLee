import importlib.util
import os
import subprocess
import sys
from pathlib import Path
import pytest
SPEC = importlib.util.spec_from_file_location("pg_rehearsal", Path(__file__).parents[1] / "scripts/ops/pg_rehearsal.py")
mod = importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(mod)

def test_sample_is_routed_only_to_referenced_table():
    assert mod._sample_tables("SELECT * FROM public.financial_data WHERE false", ["financial_data", "cash_flow_data"]) == {"financial_data"}

def test_qualified_table_is_rejected():
    try: mod._checked_tables("public.financial_data")
    except SystemExit: return
    assert False

def test_transaction_control_is_rejected_on_shared_cursor():
    for sql in ("COMMIT", "END;", "ROLLBACK TO savepoint_x"):
        try: mod._reject_transaction_control(sql)
        except RuntimeError: pass
        else: assert False, sql

def test_shell_targets_are_refused():
    try: mod._run_target(["bash", "bundle.sh"])
    except SystemExit as exc: assert exc.code == 2
    else: assert False

def attempt_bypass(_conn):
    """Target used by the integration test: bypass the patched psycopg.connect."""
    import psycopg
    dsn = os.environ.get("POSTGRES_DATABASE_URL") or os.environ["DATABASE_URL"]
    with psycopg.Connection.connect(dsn.replace("postgresql+psycopg://", "postgresql://", 1)) as other:
        other.execute("UPDATE public.financial_data SET revenue = revenue WHERE false")

@pytest.mark.skipif(not (os.getenv("POSTGRES_DATABASE_URL") or os.getenv("DATABASE_URL")), reason="PostgreSQL DSN unavailable")
def test_bypassed_connection_is_read_only_and_rehearsal_fails():
    runner = Path(__file__).parents[1] / "scripts/ops/pg_rehearsal.py"
    result = subprocess.run([
        sys.executable, str(runner), "--tables", "financial_data", "--",
        "tests.test_pg_rehearsal:attempt_bypass"
    ], capture_output=True, text=True, cwd=Path(__file__).parents[1], env=os.environ.copy())
    assert result.returncode == 1
    assert "read-only" in (result.stdout + result.stderr).lower()
