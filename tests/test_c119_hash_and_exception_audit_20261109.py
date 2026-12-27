import hashlib
import json
from pathlib import Path

from scripts.review.apply_cell_fixes import candidate_hash
from scripts.review.build_field_verification_20261003 import load_unverifiable_cells

ROOT = Path(__file__).parents[1]


def test_apply_cell_fixes_hash_uses_candidates_fallback():
    doc = json.loads((ROOT / "research_outputs/sessionA_fx_corrections_residual_v2_20261109.json").read_text())
    rows = doc.get("candidates", doc.get("candidates_dry_run", []))
    assert candidate_hash(rows) == hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()


def test_load_unverifiable_information_schema_error_is_distinguished_and_chained():
    class Conn:
        def __init__(self):
            self.rolled_back = False

        def execute(self, *_args, **_kwargs):
            raise RuntimeError("simulated information_schema unavailable")

        def rollback(self):
            self.rolled_back = True

    conn = Conn()
    import pytest
    with pytest.raises(RuntimeError, match="UNVERIFIABLE_TABLE_CHECK_FAILED: simulated information_schema unavailable") as error:
        load_unverifiable_cells(conn)
    assert conn.rolled_back is True
    assert isinstance(error.value.__cause__, RuntimeError)


def test_load_unverifiable_table_absent_returns_empty():
    class Conn:
        def execute(self, sql, *_args):
            assert "SELECT EXISTS" in sql
            return type("Result", (), {"fetchone": lambda self: (False,)})()

    assert load_unverifiable_cells(Conn()) == {}


def test_load_unverifiable_table_present_preserves_existing_result():
    class Result:
        def fetchone(self): return (True,)
        def fetchall(self): return []
    class Conn:
        def execute(self, sql, *_args):
            assert "SELECT EXISTS" in sql or "FROM financial_field_unverifiable" in sql
            return Result()

    assert load_unverifiable_cells(Conn()) == {}


def test_load_unverifiable_row_read_error_still_propagates():
    class Conn:
        def execute(self, sql, *_args):
            if "SELECT EXISTS" in sql:
                return type("Result", (), {"fetchone": lambda self: (True,)})()
            raise RuntimeError("simulated row read failure")

    import pytest
    with pytest.raises(RuntimeError, match="simulated row read failure"):
        load_unverifiable_cells(Conn())
