"""Offline regressions for the weekly material-purchase collector."""

from __future__ import annotations

import io
import zipfile

import collectors.dart_material_purchase_collector as collector


class _Response:
    status_code = 200

    def __init__(self, content: bytes):
        self.content = content


class _FailOnceConnection:
    def __init__(self):
        self.calls = 0
        self.rollbacks = 0
        self.commits = 0
        self.params = []

    def execute(self, sql, params):
        self.calls += 1
        assert "report_type" in sql
        self.params.append(params)
        if self.calls == 1:
            raise RuntimeError('psycopg.errors.NotNullViolation: report_type')

    def rollback(self):
        self.rollbacks += 1

    def commit(self):
        self.commits += 1


def test_full_dart_xml_preserves_explicit_consolidated_basis(monkeypatch):
    # This is a complete stored XML member, not a hand-made parser fragment.
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <DOCUMENT><HEADER>사업보고서 원재료 및 생산설비 (단위 : 천원)</HEADER>
    <BODY><TE ACODE="ifrs-full_RawMaterialsAndConsumablesUsed" ACONTEXT="CFY2022dFY_ifrs-full_ConsolidatedAndSeparateFinancialStatementsAxis_ifrs-full_ConsolidatedMember" ADECIMAL="0">14734820000</TE></BODY></DOCUMENT>""".encode()
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr("document.xml", xml)
    monkeypatch.setattr(collector.requests, "get", lambda *args, **kwargs: _Response(payload.getvalue()))
    monkeypatch.setattr(collector.time, "sleep", lambda *_args: None)

    assert collector.download_and_extract("receipt", "key", 2022) == (14734820000000.0, "CFS")


def test_bad_row_is_counted_without_aborting_next_write():
    conn = _FailOnceConnection()

    assert not collector._save_material_purchase(
        conn, "373220", 2022, "annual", "CFS", 14734820000000.0, "receipt-1"
    )
    assert collector._save_material_purchase(
        conn, "005930", 2022, "annual", "CFS", 1000000000.0, "receipt-2"
    )
    assert conn.rollbacks == 1
    assert conn.commits == 1
    assert conn.params[-1][3] == "CFS"
