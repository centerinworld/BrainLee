import json
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes.gems_dossier import build_dossier, get_dossier, router


def topic():
    return {"topic_key": "semiconductor", "label": "반도체"}


def run(run_id, *, status="done", report=None, ledger=None, files=None, finished=None):
    return {"id": run_id, "topic_key": "semiconductor", "status": status, "account": "acct", "source_count": 2,
            "source_files": files or [], "report_text": report if report is not None else "x" * 1600,
            "error": "boom" if status == "failed" else None, "started_at": f"2026-10-{run_id:02d} 08:00:00",
            "finished_at": finished or f"2026-10-{run_id:02d} 09:00:00", "ledger_json": ledger}


def ledger(*, claim="수요는 견조하다", status="new", as_of="2026-10-01", catalyst_date="2026-11"):
    return json.dumps({"theses": [{"id": "T1", "claim": claim, "stance": "bull", "status": status, "confidence": 0.8, "evidence": f"e{status}"}],
                       "kpis": [{"name": "출하량", "unit": "백만", "value": len(as_of), "as_of": as_of, "source": "IR"}],
                       "catalysts": [{"date": catalyst_date, "event": "실적 발표", "watch": "가이던스"}],
                       "companies": [{"name": "A사", "stance": "bull", "reason": "수주"}]}, ensure_ascii=False)


def test_no_runs_and_failed_runs_have_safe_gaps():
    empty = build_dossier(topic(), [], date(2026, 11, 25))
    assert empty["header"]["runs_done"] == 0 and "성공한 연구 회차가 없습니다" in empty["coverage_notes"]
    failed = build_dossier(topic(), [run(1, status="failed")], date(2026, 11, 25))
    assert failed["header"]["runs_failed"] == 1 and failed["latest_report"] is None
    invalid = build_dossier(topic(), [run(1, ledger="not-json"), run(2, ledger=None)], date(2026, 11, 25))
    assert "원장 JSON 없음" in invalid["coverage_notes"]


def test_thesis_timeline_kpi_ordering_and_quality_gate():
    rows = [run(1, ledger=ledger(status="new", as_of="2026-10-01")), run(2, ledger=ledger(status="strengthened", as_of="2026-10-10")), run(3, ledger=ledger(status="maintained", as_of="2026-10-05"), report="short")]
    result = build_dossier(topic(), rows, date(2026, 11, 25))
    assert result["header"]["runs_done"] == 2
    thesis = result["thesis_history"][0]
    assert thesis["status"] == "strengthened" and len(thesis["timeline"]) == 2
    assert result["kpi_series"][0]["points"][0]["as_of"] == "2026-10-01"
    assert "KPI 1개 시점뿐이라 추이 불가" not in result["coverage_notes"]


def test_catalyst_dedupe_upcoming_and_source_file_formats():
    rows = [run(1, ledger=ledger(catalyst_date="2026-11"), files='["a_20261030.pdf", "b.pdf"]'),
            run(2, ledger=ledger(catalyst_date="2026-12-01"), files="b.pdf\nc.pdf")]
    result = build_dossier(topic(), rows, date(2026, 11, 25))
    assert len(result["catalysts"]) == 2
    assert result["catalysts"][0]["upcoming"] is True
    assert {item["file_name"] for item in result["analyst_reports"]} == {"a_20261030.pdf", "b.pdf", "c.pdf"}
    assert next(item for item in result["analyst_reports"] if item["file_name"] == "a_20261030.pdf")["date"] == "2026-10-30"


def test_unknown_topic_route_helper_returns_404(monkeypatch):
    monkeypatch.setattr("routes.gems_dossier._load_rows", lambda topic_key=None: ([], []))
    with pytest.raises(Exception) as exc:
        get_dossier("does-not-exist")
    assert getattr(exc.value, "status_code", None) == 404


def test_route_shape_is_read_only_helper(monkeypatch):
    monkeypatch.setattr("routes.gems_dossier._load_rows", lambda topic_key=None: ([topic()], [run(1, ledger=ledger())]))
    app = FastAPI()
    app.include_router(router, prefix="/api/gems")
    response = TestClient(app).get("/api/gems/sector-dossier/semiconductor")
    assert response.status_code == 200
    assert response.json()["header"]["runs_done"] == 1
