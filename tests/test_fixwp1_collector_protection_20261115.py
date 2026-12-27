from write_protection import safe_collector_update


class _Result:
    def __init__(self, row=None, rows=()):
        self._row = row
        self._rows = list(rows)

    def fetchone(self):
        return self._row

    def fetchall(self):
        return self._rows

    def keys(self):
        return ["id", "data_source", "depreciation_amortization", "operating_cf", "revenue"]


class _Row:
    _mapping = {"id": 529459, "data_source": "dart_q2_verified", "depreciation_amortization": 173000000,
                "operating_cf": 10, "revenue": 20}


class _Conn:
    __class__ = type("SqlAlchemyConn", (), {"__module__": "sqlalchemy.fake"})

    def __init__(self, logs=()):
        self.logs = list(logs)
        self.updates = []

    def execute(self, sql, params=None):
        sql = str(sql)
        if "data_fix_log" in sql:
            return _Result(rows=self.logs)
        if sql.lstrip().upper().startswith("SELECT"):
            return _Result(row=_Row())
        self.updates.append((sql, params))
        return _Result()


class _LegacyConn(_Conn):
    def execute(self, sql, params=None):
        sql = str(sql)
        if "data_fix_log" in sql:
            return _Result(rows=[("008700/2026Q2/operating_cf", "10", "99", "legacy approval", "approval_ref=user_approved_wp2")])
        if "SELECT id FROM financial_data" in sql:
            return _Result(rows=[(529459,)])
        return super().execute(sql, params)


def test_approved_apply_cell_is_not_overwritten(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    conn = _Conn([
        ("financial_data/529459/depreciation_amortization", "173000000", "apply_cell_fixes", "apply_cell_fixes"),
    ])
    result = safe_collector_update(conn, "financial_data", 529459, {"depreciation_amortization": 173140943})
    assert result["updated"] is False
    assert result["protected_fields"] == ["depreciation_amortization"]
    assert conn.updates == []


def test_unprotected_cell_is_updated(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    conn = _Conn()
    result = safe_collector_update(conn, "financial_data", 529459, {"depreciation_amortization": 173140943})
    assert result["updated"] is True
    assert conn.updates


def test_legacy_business_scope_protects_only_named_cell(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    conn = _LegacyConn()
    result = safe_collector_update(conn, "financial_data", 529459,
                                   {"operating_cf": 99, "revenue": 21})
    assert result["protected_fields"] == ["operating_cf"]
    assert result["protected_fields_count"] == 1
    assert result["updated_fields_count"] == 1
    assert len(conn.updates) == 1
    assert "revenue" in conn.updates[0][0]


def test_health_outcome_keeps_counts_in_details(tmp_path, monkeypatch):
    import collection_health
    monkeypatch.setattr(collection_health, "LEDGER_DB", tmp_path / "health.db")
    collection_health.record_collection_outcome(
        "FIX-WP1-test", attempted=3, inserted=1,
        details={"updated": 1, "protected_skipped": 1},
    )
    row = collection_health.latest_collection_runs(1)[0]
    assert row["details"]["attempted"] == 3
    assert row["details"]["inserted"] == 1
    assert row["details"]["updated"] == 1
    assert row["details"]["protected_skipped"] == 1


def test_legacy_scope_without_approval_marker_is_fail_closed(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    class Conn(_LegacyConn):
        def execute(self, sql, params=None):
            sql = str(sql)
            if "data_fix_log" in sql:
                return _Result(rows=[("008700/2026Q2/operating_cf", "10", "99", "legacy approval", "legacy")])
            return super().execute(sql, params)
    result = safe_collector_update(Conn(), "financial_data", 529459, {"operating_cf": 99})
    assert result["updated"] is True


def test_ordinary_safe_update_uses_approval_protection(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    conn = _Conn([("financial_data/529459/depreciation_amortization", "173000000", "apply_cell_fixes", "approval_ref=user_approved_wp3")])
    result = wp.safe_update(conn, "financial_data", 529459, {"depreciation_amortization": 173140943})
    assert result["protected_fields"] == ["depreciation_amortization"]
    assert conn.updates == []


def test_override_requires_nonempty_approval_ref(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    conn = _Conn([("financial_data/529459/depreciation_amortization", "173000000", "apply_cell_fixes", "approval_ref=user_approved_wp3")])
    monkeypatch.setattr(wp, "approval_ref_authorizes_cell", lambda *args: True)
    blocked = wp.safe_update(conn, "financial_data", 529459, {"depreciation_amortization": 173140943}, approval_ref="")
    assert blocked["protected_fields"] == ["depreciation_amortization"]
    monkeypatch.setattr(wp, "_approval_override_caller_allowed", lambda: True)
    overridden = wp.safe_update(conn, "financial_data", 529459, {"depreciation_amortization": 173140943}, approval_ref="user_approved_wp3")
    assert overridden["updated"] is True


def test_approval_override_allowlist_is_explicit():
    import write_protection as wp
    assert "scripts/review/apply_cell_fixes.py" in wp._APPROVED_OVERRIDE_CALLERS
    assert "scripts/ops/arbitrary_repair.py" not in wp._APPROVED_OVERRIDE_CALLERS


def test_approval_override_is_denied_to_disallowed_caller(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_approval_override_caller_allowed", lambda: False)
    monkeypatch.setattr(wp, "approval_ref_authorizes_cell", lambda *args: True)
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    conn = _Conn([("financial_data/529459/depreciation_amortization", "173000000", "apply_cell_fixes", "apply_cell_fixes")])
    result = wp.safe_update(conn, "financial_data", 529459,
                            {"depreciation_amortization": 173140943},
                            approval_ref="valid-but-disallowed")
    assert result["updated"] is False
    assert result["protected_fields"] == ["depreciation_amortization"]


def test_override_rejects_foreign_approval_ref_and_logs(monkeypatch, caplog):
    import logging
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})
    monkeypatch.setattr(wp, "approval_ref_authorizes_cell", lambda *args: False)
    conn = _Conn([("financial_data/529459/depreciation_amortization", "173000000", "apply_cell_fixes", "apply_cell_fixes")])
    with caplog.at_level(logging.WARNING, logger="write_protection"):
        result = wp.safe_update(conn, "financial_data", 529459,
                                {"depreciation_amortization": 173140943},
                                approval_ref="foreign-ref")
    assert result["updated"] is False
    assert result["protected_fields"] == ["depreciation_amortization"]
    assert "unauthorized approval override" in caplog.text


def test_qnone_annual_scope_matches_annual_rows(monkeypatch):
    import write_protection as wp
    monkeypatch.setattr(wp, "_sa_text", lambda value: value)
    monkeypatch.setattr(wp, "_APPROVED_CELL_CACHE", {})

    class AnnualConn(_LegacyConn):
        def execute(self, sql, params=None):
            sql = str(sql)
            if "data_fix_log" in sql:
                return _Result(rows=[("008700/2022QNone/operating_cf", "10", "99", "legacy", "approval_ref=user_approved_qnone")])
            if "SELECT id FROM financial_data" in sql:
                assert "is_annual" in sql
                return _Result(rows=[(529459,)])
            return super().execute(sql, params)

    result = wp.safe_update(AnnualConn(), "financial_data", 529459, {"operating_cf": 99})
    assert result["protected_fields"] == ["operating_cf"]


def test_durable_writer_metrics_flush_to_tmp_ledger(tmp_path, monkeypatch):
    import collection_health
    import write_protection as wp
    monkeypatch.setattr(collection_health, "LEDGER_DB", tmp_path / "health.db")
    wp._WRITE_METRICS.clear()
    wp._WRITE_METRICS_FLUSHED = False
    wp._record_metrics("tests.wp3", {"updated_fields_count": 2, "protected_fields_count": 1})
    run_id = wp.flush_write_protection_metrics()
    row = collection_health.latest_collection_runs(1)[0]
    assert run_id == row["run_id"]
    assert row["details"]["writers"]["tests.wp3"] == {"updated": 2, "protected_skipped": 1}


def test_approval_ref_is_bound_to_latest_decision_and_exact_artifact_cell(tmp_path, monkeypatch):
    import json, sqlite3
    import write_protection as wp
    ledger = tmp_path / "agent_bus.db"
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE approvals (id INTEGER PRIMARY KEY, approval_ref TEXT, decision TEXT, question TEXT)")
        db.execute("INSERT INTO approvals VALUES (1, 'ref-1', 'approve', '산출물 candidates.json')")
        db.commit()
    artifact = tmp_path / "candidates.json"
    artifact.write_text(json.dumps({"candidates": [{"table": "financial_data", "row_id": 529459, "field": "eps"}]}))
    monkeypatch.setattr(wp, "_APPROVAL_LEDGER", ledger)
    # The resolver uses runtime/research_outputs for relative artifacts; an
    # absolute artifact in the ledger question is the real deployment form.
    with sqlite3.connect(ledger) as db:
        db.execute("UPDATE approvals SET question=? WHERE approval_ref='ref-1'", (f"artifact {artifact}",))
        db.commit()
    assert wp.approval_ref_authorizes_cell("financial_data", 529459, "eps", "ref-1")
    assert not wp.approval_ref_authorizes_cell("financial_data", 529459, "revenue", "ref-1")
    with sqlite3.connect(ledger) as db:
        db.execute("INSERT INTO approvals VALUES (2, 'ref-1', 'reject', 'artifact %s')" % artifact)
        db.commit()
    assert not wp.approval_ref_authorizes_cell("financial_data", 529459, "eps", "ref-1")


def test_periodic_flush_can_record_multiple_writer_snapshots(tmp_path, monkeypatch):
    import collection_health
    import write_protection as wp
    monkeypatch.setattr(collection_health, "LEDGER_DB", tmp_path / "health.db")
    wp._WRITE_METRICS.clear(); wp._WRITE_METRICS_FLUSHED = False
    wp._record_metrics("scheduler.writer", {"updated_fields_count": 1, "protected_fields_count": 0})
    wp.flush_write_protection_metrics()
    wp._record_metrics("scheduler.writer", {"updated_fields_count": 2, "protected_fields_count": 1})
    wp.flush_write_protection_metrics()
    rows = collection_health.latest_collection_runs(2)
    assert rows[0]["details"]["writers"]["scheduler.writer"] == {"updated": 2, "protected_skipped": 1}
    with collection_health._connect_ledger() as db:
        assert db.execute("SELECT COUNT(*) FROM collection_job_runs WHERE job_name='write_protection'").fetchone()[0] == 2


def test_metrics_flushes_at_500_updates(monkeypatch):
    import write_protection as wp
    calls = []
    wp._WRITE_METRICS.clear()
    monkeypatch.setattr(wp, "flush_write_protection_metrics", lambda: calls.append(1))
    wp._record_metrics("threshold.test", {"updated_fields_count": 499, "protected_fields_count": 0})
    assert calls == []
    wp._record_metrics("threshold.test", {"updated_fields_count": 1, "protected_fields_count": 0})
    assert calls == [1]
    wp._WRITE_METRICS.clear()


def test_atexit_flush_failure_is_contained(monkeypatch):
    import write_protection as wp
    wp._WRITE_METRICS.clear()
    wp._record_metrics("shutdown.test", {"updated_fields_count": 1, "protected_fields_count": 0})
    monkeypatch.setattr(wp, "flush_write_protection_metrics", lambda: (_ for _ in ()).throw(RuntimeError("ledger down")))
    wp._flush_at_exit()  # must not raise during interpreter shutdown
    assert wp.write_protection_metrics()["shutdown.test"]["updated"] == 1
    wp._WRITE_METRICS.clear()
