"""Approval gate tests for the real register_explained_exceptions CLI entrypoint."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.review import register_explained_exceptions_20261009 as mod


def _ledger(tmp_path: Path, rows: list[tuple[str, str]], name="agent_bus.db") -> Path:
    path = tmp_path / name
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE approvals (id INTEGER PRIMARY KEY, approval_ref TEXT, decision TEXT)")
        db.executemany(
            "INSERT INTO approvals(approval_ref, decision) VALUES (?, ?)", rows
        )
        db.commit()
    return path


def _run_cli(tmp_path: Path, approval_db: Path, ref: str | None):
    exits: list[str] = []
    exit_codes: list[int] = []
    argv = ["register_explained_exceptions_20261009.py", "--apply"]
    if ref is not None:
        argv += ["--approval-ref", ref]
    with patch.object(mod, "APPROVAL_DB", approval_db), \
         patch.object(mod, "connect_primary_db", return_value=MagicMock()) as connect, \
         patch.object(sys, "argv", argv), \
         patch.object(sys, "exit", side_effect=lambda message="": exits.append(str(message)) or (_ for _ in ()).throw(SystemExit(message))):
        try:
            mod.main()
        except SystemExit as error:
            exit_codes.append(int(error.code or 0))
    return connect, exits, exit_codes


def test_cli_accepts_exact_current_approval(tmp_path):
    ledger = _ledger(tmp_path, [("gate-ref", "approve")])
    assert mod.approval_ref_is_currently_approved("gate-ref", ledger)


def test_cli_rejects_missing_unknown_unapproved_and_malformed_refs(tmp_path):
    ledger = _ledger(tmp_path, [("reject-ref", "reject")])
    for ref in (None, "unknown-ref", "reject-ref", " bad-ref"):
        connect, exits, exit_codes = _run_cli(tmp_path, ledger, ref)
        assert not connect.called
        assert exit_codes == [2]


def test_cli_rejects_revoked_or_superseded_latest_decision(tmp_path):
    for decision in ("expired", "superseded"):
        ledger = _ledger(tmp_path, [("same-ref", "approve"), ("same-ref", decision)], f"{decision}.db")
        connect, exits, exit_codes = _run_cli(tmp_path, ledger, "same-ref")
        assert not connect.called
        assert exit_codes == [2]


def test_dry_run_does_not_require_approval_ref(tmp_path):
    # This is a CLI-level assertion: dry-run reaches the primary DB instead of
    # consulting the approval ledger.  The full fixture-backed dry-run output
    # contract remains covered by the legacy test module.
    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = []
    conn.execute.return_value.fetchone.return_value = [0]
    with patch.object(mod, "connect_primary_db", return_value=conn), \
         patch.object(sys, "argv", ["register_explained_exceptions_20261009.py"]), \
         patch.object(mod, "APPROVAL_DB", tmp_path / "does-not-exist.db"), \
         patch("builtins.print") as printed:
        mod.main()
    assert printed.called
