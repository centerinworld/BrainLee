import importlib.util
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient


ROOT = Path(__file__).parents[1]


def load_cli():
    path = ROOT / "scripts/ops/gems_topic_deep_research.py"
    spec = importlib.util.spec_from_file_location("gems_topic_cli_quality", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def source(source_id=1, **overrides):
    value = {"id": source_id, "path": "/fixture/report.pdf", "file_name": "반도체_fixture.pdf",
             "stock_name": "fixture", "stock_code": "000000", "date": "2026-11-18"}
    value.update(overrides)
    return value


def test_cli_contract_rejects_malformed_duplicate_stale_and_empty():
    cli = load_cli()
    assert cli.validate_research_contract("semiconductor", []) == "no_sources"
    assert cli.validate_research_contract("semiconductor", [source(path="")]) == "malformed_source_metadata"
    assert cli.validate_research_contract("semiconductor", [source(), source()]) == "duplicate_source_ids"
    assert cli.validate_research_contract("semiconductor", [source()], 99, False) == "stale_previous_run"
    assert cli.validate_research_contract("semiconductor", [source()], report_text="short") == "report_too_short"


def test_cli_contract_accepts_cumulative_linkage_and_dry_run_does_not_write(monkeypatch):
    cli = load_cli()
    writes = []

    class Conn:
        def execute(self, sql, *args):
            writes.append(sql.strip().split()[0].upper())
            if sql.lstrip().startswith("SELECT id, report_text"):
                return type("R", (), {"fetchone": lambda self: (41, "x" * cli.MIN_REPORT_CHARS, None)})()
            return type("R", (), {"fetchall": lambda self: []})()
        def commit(self): writes.append("COMMIT")
        def close(self): pass

    monkeypatch.setattr(cli, "choose_sources", lambda *args, **kwargs: [source()])
    monkeypatch.setattr(cli, "build_fact_pack", lambda *args, **kwargs: "")
    monkeypatch.setattr(cli, "ensure_tables", lambda conn: None)
    monkeypatch.setattr(cli, "connect_primary_db", lambda **kwargs: Conn())
    result = cli.run_topic("semiconductor", ["1"], 6, 120, 1, True)
    assert result["previous_run"] == 41
    assert "INSERT" not in writes and "UPDATE" not in writes


def test_public_cli_main_forwards_dry_run(monkeypatch, capsys):
    cli = load_cli()
    seen = []
    monkeypatch.setattr(cli, "RunLock", lambda path: type("Lock", (), {"__enter__": lambda self: self, "__exit__": lambda *args: None})())
    monkeypatch.setattr(cli, "run_topic", lambda *args: seen.append(args) or {"status": "ok", "sources": []})
    monkeypatch.setattr(sys, "argv", ["gems_topic_deep_research.py", "--topic", "semiconductor", "--dry-run"])
    cli.main()
    assert seen and seen[0][-1] is True
    assert '"status": "ok"' in capsys.readouterr().out


def test_route_marks_done_short_body_failed(monkeypatch):
    import routes.gems as gems

    class Result:
        def fetchall(self):
            return [(1, "semiconductor", "반도체", "done", "1", 1, "[]", "too short", None, None, None, None, None, "v1", None, None)]

    class Conn:
        def execute(self, *args): return Result()
        def close(self): pass

    monkeypatch.setattr(gems, "connect_primary_db", lambda **kwargs: Conn())
    app = FastAPI()
    app.include_router(gems.router, prefix="/api/gems")
    with TestClient(app) as client:
        item = client.get("/api/gems/research").json()["items"][0]
    assert item["status"] == "failed"
    assert item["error"] == "report_too_short"
