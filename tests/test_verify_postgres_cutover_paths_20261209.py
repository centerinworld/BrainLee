from pathlib import Path

from scripts import verify_postgres_cutover as verify


def test_recovery_evidence_is_anchored_to_runtime_root():
    assert verify.RECOVERY_MANIFEST_PATH == verify.ROOT / "research_outputs/postgres_cutover/disaster_recovery_latest.json"
    assert verify.RESTORE_TEST_PATH == verify.ROOT / "research_outputs/postgres_cutover/restore_test_latest.json"


def test_frozen_sqlite_connection_uses_immutable_uri(monkeypatch):
    calls = []

    def fake_connect(database, **kwargs):
        calls.append((database, kwargs))
        return object()

    monkeypatch.setattr(verify, "_ORIGINAL_SQLITE_CONNECT", fake_connect)
    assert verify.connect_frozen_sqlite() is not None
    database, kwargs = calls[0]
    assert database == f"file:{verify.SQLITE_DB}?immutable=1"
    assert kwargs == {"uri": True, "timeout": 30}
