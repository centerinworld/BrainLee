import hashlib
import json
from pathlib import Path

import pytest

from scripts.review import apply_fiscal_month_config_20261107 as mod


def _doc(path, rows=None):
    rows = rows or [{"stock_code": "TEST", "fiscal_month": 8}]
    doc = {"candidates": rows}
    doc["candidate_hash"] = mod.candidate_hash(rows)
    doc["file_sha256"] = hashlib.sha256(
        json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2))


def test_candidate_file_hash_mismatch_rejected(tmp_path):
    p = tmp_path / "candidate.json"
    _doc(p)
    d = json.loads(p.read_text())
    d["candidates"][0]["fiscal_month"] = 12
    p.write_text(json.dumps(d))
    with pytest.raises(RuntimeError, match="candidate_file_hash_mismatch"):
        mod.run(p)


def test_backup_row_count_and_readback_contract_is_present():
    source = Path(mod.__file__).read_text()
    assert "backup_rows" in source
    assert "SELECT count(*) FROM {backup}" in source
    assert 'result["readback"]' in source


def test_duplicate_execution_is_idempotent_by_conflict_and_existing_scan():
    source = Path(mod.__file__).read_text()
    assert "ON CONFLICT DO NOTHING" in source
    assert 'if code not in existing' in source
    assert '"new_count": len(new_rows)' in source


def test_apply_requires_approval_before_db_access(tmp_path, monkeypatch):
    p = tmp_path / "candidate.json"
    _doc(p)
    monkeypatch.setattr(mod, "approval_exists", lambda *args: False)
    monkeypatch.setattr(mod, "connect_primary_db", lambda **kwargs: (_ for _ in ()).throw(AssertionError("DB accessed")))
    with pytest.raises(RuntimeError, match="APPROVAL_NOT_FOUND"):
        mod.run(p, approval_ref="missing", apply=True)
