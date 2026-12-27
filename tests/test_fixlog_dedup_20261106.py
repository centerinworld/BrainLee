from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest

from scripts.review.apply_fixlog_dedup_20261106_v1 import (
    normalized,
    verify_pair_contents,
    verify_rowcount,
)
from scripts.review.fixlog_concurrency import acquire_global_write_lock


def row(value="same", row_id=1, fixed_at="t"):
    return (row_id, fixed_at, "data_fix_log", "scope", 1, "rule", "old", value, "source", "run")


def test_duplicate_content_equal_ignores_id_and_time():
    assert normalized(row(row_id=1, fixed_at="a")) == normalized(row(row_id=2, fixed_at="b"))


def test_duplicate_content_difference_is_detectable():
    assert normalized(row("a")) != normalized(row("b"))


def test_normal_deletion_assertions_pass():
    verify_pair_contents([row(row_id=1, fixed_at="a"), row(row_id=2, fixed_at="b")])
    verify_rowcount(204, 204, "delete_rowcount")


def test_content_mismatch_raises_before_transaction_can_commit():
    with pytest.raises(AssertionError, match="pair_content_mismatch"):
        verify_pair_contents([row("old", row_id=1), row("new", row_id=2)])


def test_rowcount_mismatch_raises_and_is_rollback_trigger():
    with pytest.raises(AssertionError, match="delete_rowcount"):
        verify_rowcount(203, 204, "delete_rowcount")


def test_lock_failure_aborts():
    class BusyCursor:
        def fetchone(self):
            return (False,)

    class BusyConnection:
        def execute(self, *_args):
            return BusyCursor()

    with pytest.raises(RuntimeError, match="global advisory lock busy"):
        acquire_global_write_lock(BusyConnection())


def test_apply_contract_contains_lock_transaction_backup_delete_readback_and_approval_gate():
    text = (ROOT / "scripts/review/apply_fixlog_dedup_20261106_v1.py").read_text()
    for needle in ("acquire_global_write_lock", "BEGIN", "data_fix_log_backup_20261106_dedup", "DELETE FROM data_fix_log", "readback", "approval_ref"):
        assert needle in text
